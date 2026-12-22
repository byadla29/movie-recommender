"""Write validated MovieRecords into catalog_db, idempotently.

"Idempotent" = running the same import twice leaves the database exactly as running it once.
The key is `external_ids`: before inserting, we look up (source, external_id), e.g.
("fixture", "fx-001"). Found -> it's the same movie, so update or leave it. Not found -> insert.
The primary key on external_ids is the last line of defence: even two imports racing each
other cannot give one source id two movies (the second one fails instead).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from catalog_service.importing.records import MovieRecord
from catalog_service.models import (
    ExternalId,
    Genre,
    Movie,
    MovieCountry,
    MovieGenre,
    MovieSpokenLanguage,
    SourceMetric,
)

MOVIE_COLUMNS = (
    "title",
    "original_title",
    "overview",
    "release_date",
    "release_year",
    "runtime_minutes",
    "original_language",
    "poster_path",
)


# Other catalogues' ids an import may set for a movie (MovieRecord.other_ids). Never a
# source's OWN id: an import must not touch the ids by which other imports find their movies.
LINK_SOURCES = ("imdb",)


class Outcome(StrEnum):
    INSERTED = "inserted"
    UPDATED = "updated"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class _State:
    """Everything an import controls about one movie, in a form that is easy to compare."""

    columns: dict[str, Any]
    genres: frozenset[str]
    spoken_languages: frozenset[str]
    production_countries: frozenset[str]
    releases: dict[str, date | None]
    # Only THIS source's metric VALUES. Their as_of dates are left out on purpose: a live
    # source (Wikidata) is stamped "now" on every run, so comparing dates would call every
    # movie changed. A value that stays the same keeps its first as_of ("value since ...").
    metrics: dict[str, float]
    other_ids: dict[str, str]  # LINK_SOURCES ids, e.g. {"imdb": "tt..."}


def upsert_genres(session: Session, names: Mapping[str, str]) -> None:
    """Make sure every vocabulary genre exists (insert new ones, refresh display names)."""
    stmt = insert(Genre).values([{"slug": slug, "name": name} for slug, name in names.items()])
    session.execute(
        stmt.on_conflict_do_update(index_elements=[Genre.slug], set_={"name": stmt.excluded.name})
    )


def _columns(record: MovieRecord) -> dict[str, Any]:
    columns = {column: getattr(record, column) for column in MOVIE_COLUMNS}
    if record.release_date is not None:  # an exact date decides the year (DB check agrees)
        columns["release_year"] = record.release_date.year
    return columns


def _desired_state(record: MovieRecord) -> _State:
    return _State(
        columns=_columns(record),
        genres=record.genres,
        spoken_languages=record.spoken_languages,
        production_countries=record.production_countries,
        releases=dict(record.releases),
        metrics=dict(record.metrics),
        other_ids=dict(record.other_ids),
    )


def _metric_dates(session: Session, movie_id: uuid.UUID, source: str) -> dict[str, datetime]:
    rows = session.execute(
        select(SourceMetric.metric, SourceMetric.as_of).where(
            SourceMetric.movie_id == movie_id, SourceMetric.source == source
        )
    )
    return {metric: as_of for metric, as_of in rows}


def _current_state(session: Session, movie_id: uuid.UUID, source: str) -> _State:
    movie = session.get_one(Movie, movie_id)
    countries = session.execute(
        select(MovieCountry.country_code, MovieCountry.kind, MovieCountry.release_date).where(
            MovieCountry.movie_id == movie_id
        )
    ).all()
    metrics = session.execute(
        select(SourceMetric.metric, SourceMetric.value).where(
            SourceMetric.movie_id == movie_id, SourceMetric.source == source
        )
    ).all()
    return _State(
        columns={column: getattr(movie, column) for column in MOVIE_COLUMNS},
        genres=frozenset(
            session.scalars(select(MovieGenre.genre_slug).where(MovieGenre.movie_id == movie_id))
        ),
        spoken_languages=frozenset(
            session.scalars(
                select(MovieSpokenLanguage.language_code).where(
                    MovieSpokenLanguage.movie_id == movie_id
                )
            )
        ),
        production_countries=frozenset(c.country_code for c in countries if c.kind == "production"),
        releases={c.country_code: c.release_date for c in countries if c.kind == "release"},
        metrics={m.metric: m.value for m in metrics},
        other_ids={
            row.source: row.external_id
            for row in session.execute(
                select(ExternalId.source, ExternalId.external_id).where(
                    ExternalId.movie_id == movie_id, ExternalId.source.in_(LINK_SOURCES)
                )
            )
        },
    )


def _add_details(
    session: Session,
    movie_id: uuid.UUID,
    record: MovieRecord,
    source: str,
    metric_dates: Mapping[str, datetime],
) -> None:
    session.add_all(MovieGenre(movie_id=movie_id, genre_slug=g) for g in sorted(record.genres))
    session.add_all(
        MovieSpokenLanguage(movie_id=movie_id, language_code=code)
        for code in sorted(record.spoken_languages)
    )
    session.add_all(
        MovieCountry(movie_id=movie_id, country_code=code, kind="production")
        for code in sorted(record.production_countries)
    )
    session.add_all(
        MovieCountry(movie_id=movie_id, country_code=code, kind="release", release_date=day)
        for code, day in sorted(record.releases.items())
    )
    session.add_all(
        SourceMetric(
            movie_id=movie_id, source=source, metric=name, value=value, as_of=metric_dates[name]
        )
        for name, value in sorted(record.metrics.items())
    )
    unknown = set(record.other_ids) - set(LINK_SOURCES)
    if unknown:
        raise ValueError(f"imports may not set ids of these sources: {sorted(unknown)}")
    session.add_all(
        ExternalId(source=link_source, external_id=external_id, movie_id=movie_id)
        for link_source, external_id in sorted(record.other_ids.items())
    )


def _delete_details(session: Session, movie_id: uuid.UUID, source: str) -> None:
    for model in (MovieGenre, MovieSpokenLanguage, MovieCountry):
        session.execute(delete(model).where(model.movie_id == movie_id))
    session.execute(
        delete(SourceMetric).where(SourceMetric.movie_id == movie_id, SourceMetric.source == source)
    )
    session.execute(
        delete(ExternalId).where(
            ExternalId.movie_id == movie_id, ExternalId.source.in_(LINK_SOURCES)
        )
    )


def upsert_movie(session: Session, *, source: str, record: MovieRecord, as_of: datetime) -> Outcome:
    """Insert the movie, update it if anything changed, or leave it alone."""
    movie_id = session.scalar(
        select(ExternalId.movie_id).where(
            ExternalId.source == source, ExternalId.external_id == record.external_id
        )
    )

    if movie_id is None:
        movie = Movie(**_columns(record))
        session.add(movie)
        session.flush()  # Postgres generates the UUID; we need it for the child rows
        session.add(ExternalId(source=source, external_id=record.external_id, movie_id=movie.id))
        _add_details(session, movie.id, record, source, dict.fromkeys(record.metrics, as_of))
        session.flush()
        return Outcome.INSERTED

    current = _current_state(session, movie_id, source)
    desired = _desired_state(record)
    if current == desired:
        return Outcome.UNCHANGED  # nothing written, so updated_at stays as it was

    # A metric whose value did not change keeps the date it was first seen with that value.
    old_dates = _metric_dates(session, movie_id, source)
    metric_dates = {
        name: old_dates[name] if current.metrics.get(name) == value else as_of
        for name, value in record.metrics.items()
    }

    # Something changed: overwrite the columns, and replace the lists wholesale (simpler and
    # safer than working out which single genre/country was added or removed).
    session.execute(
        update(Movie).where(Movie.id == movie_id).values(**desired.columns, updated_at=func.now())
    )
    _delete_details(session, movie_id, source)
    _add_details(session, movie_id, record, source, metric_dates)
    session.flush()
    return Outcome.UPDATED
