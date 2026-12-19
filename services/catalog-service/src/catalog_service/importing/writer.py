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
    metrics: dict[str, tuple[float, datetime]]  # only THIS source's metrics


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


def _desired_state(record: MovieRecord, as_of: datetime) -> _State:
    return _State(
        columns=_columns(record),
        genres=record.genres,
        spoken_languages=record.spoken_languages,
        production_countries=record.production_countries,
        releases=dict(record.releases),
        metrics={name: (value, as_of) for name, value in record.metrics.items()},
    )


def _current_state(session: Session, movie_id: uuid.UUID, source: str) -> _State:
    movie = session.get_one(Movie, movie_id)
    countries = session.execute(
        select(MovieCountry.country_code, MovieCountry.kind, MovieCountry.release_date).where(
            MovieCountry.movie_id == movie_id
        )
    ).all()
    metrics = session.execute(
        select(SourceMetric.metric, SourceMetric.value, SourceMetric.as_of).where(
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
        metrics={m.metric: (m.value, m.as_of) for m in metrics},
    )


def _add_details(
    session: Session, movie_id: uuid.UUID, record: MovieRecord, source: str, as_of: datetime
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
        SourceMetric(movie_id=movie_id, source=source, metric=name, value=value, as_of=as_of)
        for name, value in sorted(record.metrics.items())
    )


def _delete_details(session: Session, movie_id: uuid.UUID, source: str) -> None:
    for model in (MovieGenre, MovieSpokenLanguage, MovieCountry):
        session.execute(delete(model).where(model.movie_id == movie_id))
    session.execute(
        delete(SourceMetric).where(SourceMetric.movie_id == movie_id, SourceMetric.source == source)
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
        _add_details(session, movie.id, record, source, as_of)
        session.flush()
        return Outcome.INSERTED

    desired = _desired_state(record, as_of)
    if _current_state(session, movie_id, source) == desired:
        return Outcome.UNCHANGED  # nothing written, so updated_at stays as it was

    # Something changed: overwrite the columns, and replace the lists wholesale (simpler and
    # safer than working out which single genre/country was added or removed).
    session.execute(
        update(Movie).where(Movie.id == movie_id).values(**desired.columns, updated_at=func.now())
    )
    _delete_details(session, movie_id, source)
    _add_details(session, movie_id, record, source, as_of)
    session.flush()
    return Outcome.UPDATED
