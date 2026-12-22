"""Reading movies, genres and languages from catalog_db.

Avoiding the "N+1 query" trap: loading 100 movies one by one, each with its genres,
languages, countries, ids and metrics, would cost 1 + 100 x 5 = 501 queries. Here every
table is read ONCE for all requested movies (`WHERE movie_id IN (...)`), so any batch costs
6 queries, and the pieces are grouped by movie in Python.

Adult titles are never returned: to the read API they do not exist.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from catalog_service.domain.movies import MetricValue, MovieData
from catalog_service.models import (
    ExternalId,
    Genre,
    Movie,
    MovieCountry,
    MovieGenre,
    MovieSpokenLanguage,
    SourceMetric,
)


@dataclass(frozen=True)
class GenreCount:
    slug: str
    name: str
    movie_count: int


@dataclass(frozen=True)
class LanguageCount:
    code: str
    movie_count: int


def _grouped(rows: Iterable[Any]) -> defaultdict[uuid.UUID, list[Any]]:
    """[(movie_id, a, b), ...] -> {movie_id: [(a, b), ...]} (or [a, ...] for one column)."""
    groups: defaultdict[uuid.UUID, list[Any]] = defaultdict(list)
    for movie_id, *rest in rows:
        groups[movie_id].append(rest[0] if len(rest) == 1 else tuple(rest))
    return groups


def load_movies(session: Session, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, MovieData]:
    """The requested movies that exist (and aren't adult), keyed by id. Order is up to caller."""
    if not ids:
        return {}
    movies = session.execute(
        # Named columns, not the whole row: skips search_tsv, which only search needs.
        select(
            Movie.id,
            Movie.title,
            Movie.original_title,
            Movie.overview,
            Movie.release_date,
            Movie.release_year,
            Movie.runtime_minutes,
            Movie.original_language,
            Movie.poster_path,
            Movie.updated_at,
        ).where(Movie.id.in_(ids), Movie.adult.is_(False))
    ).all()
    found = [movie.id for movie in movies]
    if not found:
        return {}

    genres = _grouped(
        session.execute(
            select(MovieGenre.movie_id, MovieGenre.genre_slug).where(MovieGenre.movie_id.in_(found))
        )
    )
    languages = _grouped(
        session.execute(
            select(MovieSpokenLanguage.movie_id, MovieSpokenLanguage.language_code).where(
                MovieSpokenLanguage.movie_id.in_(found)
            )
        )
    )
    countries = _grouped(
        session.execute(
            select(
                MovieCountry.movie_id,
                MovieCountry.country_code,
                MovieCountry.kind,
                MovieCountry.release_date,
            ).where(MovieCountry.movie_id.in_(found))
        )
    )
    external_ids = _grouped(
        session.execute(
            select(ExternalId.movie_id, ExternalId.source, ExternalId.external_id).where(
                ExternalId.movie_id.in_(found)
            )
        )
    )
    metrics = _grouped(
        session.execute(
            select(
                SourceMetric.movie_id,
                SourceMetric.source,
                SourceMetric.metric,
                SourceMetric.value,
                SourceMetric.as_of,
            ).where(SourceMetric.movie_id.in_(found))
        )
    )

    result: dict[uuid.UUID, MovieData] = {}
    for movie in movies:
        movie_countries = countries[movie.id]
        result[movie.id] = MovieData(
            id=movie.id,
            title=movie.title,
            original_title=movie.original_title,
            overview=movie.overview,
            release_date=movie.release_date,
            release_year=movie.release_year,
            runtime_minutes=movie.runtime_minutes,
            original_language=movie.original_language,
            poster_path=movie.poster_path,
            updated_at=movie.updated_at,
            genres=tuple(sorted(genres[movie.id])),
            spoken_languages=tuple(sorted(languages[movie.id])),
            production_countries=tuple(
                sorted(code for code, kind, _ in movie_countries if kind == "production")
            ),
            releases=tuple(
                sorted((code, day) for code, kind, day in movie_countries if kind == "release")
            ),
            external_ids=dict(external_ids[movie.id]),
            metrics={
                (source, name): MetricValue(value=value, as_of=as_of)
                for source, name, value, as_of in metrics[movie.id]
            },
        )
    return result


def genre_counts(session: Session) -> list[GenreCount]:
    """Every genre we know, with how many (non-adult) movies have it; 0 is allowed."""
    rows = session.execute(
        select(Genre.slug, Genre.name, func.count(Movie.id))
        .select_from(Genre)
        .outerjoin(MovieGenre, MovieGenre.genre_slug == Genre.slug)
        .outerjoin(Movie, (Movie.id == MovieGenre.movie_id) & Movie.adult.is_(False))
        .group_by(Genre.slug, Genre.name)
        .order_by(Genre.name)
    ).all()
    return [GenreCount(slug=slug, name=name, movie_count=count) for slug, name, count in rows]


def language_counts(session: Session) -> list[LanguageCount]:
    """Original languages that actually occur in the catalog, most common first."""
    count = func.count()
    rows = session.execute(
        select(Movie.original_language, count)
        .where(Movie.adult.is_(False), Movie.original_language.is_not(None))
        .group_by(Movie.original_language)
        .order_by(count.desc(), Movie.original_language)
    ).all()
    # (the WHERE already drops NULLs; the `if` just tells the type checker)
    return [LanguageCount(code=code, movie_count=n) for code, n in rows if code is not None]
