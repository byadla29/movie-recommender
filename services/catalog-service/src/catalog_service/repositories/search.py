"""Search & browse SQL: find the ids of one page of movies, in order.

The page's movie details are then loaded by `movies.load_movies` (6 more queries), so a
search costs a fixed number of queries no matter how many results a page has.

How text search works here (both use indexes from migration 0002):
* Full text: `search_tsv @@ 'lantern:* & kee:*'` = every typed word starts a word of the
  title or original title. Exact and fast, but no typo tolerance.
* Trigrams: `'lantrn' <% title` = the text resembles part of the title (pg_trgm
  word_similarity >= TYPO_THRESHOLD). Typo-tolerant ("lantrn" finds "Lantern").
A movie matches if either says yes.
"""

import uuid
from typing import Any

from sqlalchemy import Float, and_, case, cast, func, literal, or_, select
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.elements import ColumnElement

from catalog_service.domain.movies import POPULARITY_METRIC, SOURCE_PREFERENCE
from catalog_service.domain.search import (
    MIN_VOTES_FOR_RATING_SORT,
    TYPO_THRESHOLD,
    Position,
    SearchFilters,
    Sort,
    SortKey,
    prefix_tsquery,
)
from catalog_service.models import Movie, MovieCountry, MovieGenre, SourceMetric


def _source_rank(source: Any) -> ColumnElement[int]:
    """1 for 'tmdb', 2 for 'fixture': ORDER BY this picks the preferred source first."""
    return func.array_position(array(SOURCE_PREFERENCE), source)


def _popularity() -> ColumnElement[Any]:
    """The same popularity the API shows (pick_popularity): preferred source first."""
    return (
        select(SourceMetric.value)
        .where(
            SourceMetric.movie_id == Movie.id,
            # each source's own popularity metric, e.g. wikidata -> "sitelinks"
            or_(
                *(
                    and_(SourceMetric.source == source, SourceMetric.metric == metric)
                    for source, metric in POPULARITY_METRIC.items()
                )
            ),
        )
        .order_by(_source_rank(SourceMetric.source))
        .limit(1)
        .scalar_subquery()
    )


def _rating() -> ColumnElement[Any]:
    """The rating the API shows (pick_rating: mean + count from ONE source, count >= 1),
    but only as a sort value when it has enough votes; otherwise NULL (sorted last)."""
    mean, count = aliased(SourceMetric), aliased(SourceMetric)
    return (
        select(case((count.value >= MIN_VOTES_FOR_RATING_SORT, mean.value), else_=None))
        .where(
            mean.movie_id == Movie.id,
            mean.metric == "vote_average",
            mean.source.in_(SOURCE_PREFERENCE),
            count.movie_id == Movie.id,
            count.source == mean.source,
            count.metric == "vote_count",
            count.value >= 1,
        )
        .order_by(_source_rank(mean.source))
        .limit(1)
        .scalar_subquery()
    )


def _text_match(q: str) -> tuple[ColumnElement[bool], ColumnElement[float]]:
    """(does it match?, how well?) for search text q."""
    words = prefix_tsquery(q)
    full_text = Movie.search_tsv.op("@@")(func.to_tsquery("simple", words)) if words else None
    typo = literal(q).op("<%")(Movie.title)
    matches = or_(full_text, typo) if full_text is not None else typo
    # relevance = 1 if every word was found + how well the text fits inside the title
    # + how alike the whole title is (so "Iron Monsoon" beats "Monsoon Express" for "monsoon")
    bonus = case((full_text, 1.0), else_=0.0) if full_text is not None else literal(0.0)
    relevance = cast(
        bonus + func.word_similarity(q, Movie.title) + func.similarity(q, Movie.title), Float
    )
    return matches, relevance


def _sort_key(sort: Sort, relevance: ColumnElement[float] | None) -> ColumnElement[Any]:
    if sort is Sort.RELEVANCE:
        assert relevance is not None, "relevance needs a search text"
        return relevance
    if sort is Sort.POPULARITY:
        return _popularity()
    if sort is Sort.RATING:
        return _rating()
    # Newest first. A film known only by its year sorts as 1 January of that year (after the
    # exact dates of that year). This value is only used for ordering, never shown.
    return func.coalesce(Movie.release_date, func.make_date(Movie.release_year, 1, 1))


def _after(key: ColumnElement[Any], movie_id: ColumnElement[uuid.UUID], after: Position) -> Any:
    """Rows that come AFTER `after` in the order: key DESC NULLS LAST, then id ASC."""
    if after.key is None:  # we are already in the NULL tail: only higher ids remain
        return and_(key.is_(None), movie_id > after.id)
    return or_(
        key < after.key,
        and_(key == after.key, movie_id > after.id),
        key.is_(None),
    )


def search_page(
    session: Session, filters: SearchFilters, sort: Sort, limit: int, after: Position | None
) -> list[tuple[uuid.UUID, SortKey]]:
    """Up to `limit` (movie id, sort value) pairs, in order, after `after`."""
    conditions: list[Any] = [Movie.adult.is_(False)]
    relevance = None
    if filters.q:
        # Typo tolerance for `<%`. Local: reset automatically when this transaction ends.
        session.execute(
            select(func.set_config("pg_trgm.word_similarity_threshold", str(TYPO_THRESHOLD), True))
        )
        matches, relevance = _text_match(filters.q)
        conditions.append(matches)
    if filters.genres:
        conditions.append(
            select(MovieGenre.movie_id)
            .where(MovieGenre.movie_id == Movie.id, MovieGenre.genre_slug.in_(filters.genres))
            .exists()
        )
    if filters.languages:
        conditions.append(Movie.original_language.in_(filters.languages))
    if filters.countries:
        conditions.append(
            select(MovieCountry.movie_id)
            .where(
                MovieCountry.movie_id == Movie.id,
                MovieCountry.kind == "release",
                MovieCountry.country_code.in_(filters.countries),
            )
            .exists()
        )
    # release_year is set whenever the year is known (also when the exact day isn't).
    if filters.year_from is not None:
        conditions.append(Movie.release_year >= filters.year_from)
    if filters.year_to is not None:
        conditions.append(Movie.release_year <= filters.year_to)

    # Inner query: every match with its sort value. Outer query: keyset + order + limit.
    # MATERIALIZED = compute each movie's sort value ONCE. Without it, Postgres pasted the
    # popularity subquery into the ORDER BY and into each part of the keyset condition, so
    # it ran up to 4 times per movie (measured: page 10 cost ~2x page 1 on 5k movies).
    matched = (
        select(Movie.id.label("id"), _sort_key(sort, relevance).label("key"))
        .where(*conditions)
        .cte("matched")
        .prefix_with("MATERIALIZED")
    )
    page = select(matched.c.id, matched.c.key)
    if after is not None:
        page = page.where(_after(matched.c.key, matched.c.id, after))
    page = page.order_by(matched.c.key.desc().nulls_last(), matched.c.id).limit(limit)
    return [(row.id, row.key) for row in session.execute(page)]
