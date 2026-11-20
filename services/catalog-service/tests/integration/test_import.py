"""Import tests against the real Compose Postgres (inside rolled-back transactions).

Run:  RUN_INTEGRATION=1 uv run pytest tests/integration
"""

import os
from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from catalog_service.importing.fixtures import FixtureSet, load_fixture
from catalog_service.importing.records import MovieRecord
from catalog_service.importing.runner import ImportSummary, import_movies
from catalog_service.models import (
    ExternalId,
    Genre,
    ImportRun,
    Movie,
    MovieCountry,
    MovieGenre,
    MovieSpokenLanguage,
    SourceMetric,
)
from catalog_service.vocabulary import load_vocabulary

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1 to run"
)


@pytest.fixture
def empty_catalog(session: Session) -> Session:
    """Start from an empty catalog. Only inside this test's transaction: rolled back after."""
    session.execute(delete(Movie))
    session.execute(delete(ImportRun))
    return session


@pytest.fixture
def fixture() -> FixtureSet:
    return load_fixture()


def _import(session: Session, fixture: FixtureSet, records: list[MovieRecord]) -> ImportSummary:
    return import_movies(
        session,
        source="fixture",
        license_note=fixture.license_note,
        as_of=fixture.as_of,
        records=records,
        genre_names=load_vocabulary().genre_names,
    )


def _count(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def _movie_id(session: Session, external_id: str) -> object:
    return session.scalar(
        select(ExternalId.movie_id).where(
            ExternalId.source == "fixture", ExternalId.external_id == external_id
        )
    )


def test_first_import_inserts_every_movie(empty_catalog: Session, fixture: FixtureSet) -> None:
    session = empty_catalog

    summary = _import(session, fixture, fixture.records)

    assert (summary.inserted, summary.updated, summary.skipped) == (30, 0, 0)
    assert _count(session, Movie) == 30
    assert _count(session, ExternalId) == 30
    assert _count(session, Genre) == len(load_vocabulary().genre_names)

    run = session.get_one(ImportRun, summary.run_id)
    assert run.status == "succeeded"
    assert (run.inserted, run.updated, run.skipped) == (30, 0, 0)
    assert run.finished_at is not None and run.finished_at >= run.started_at
    assert run.license_note == fixture.license_note


def test_imported_movie_has_all_its_details(empty_catalog: Session, fixture: FixtureSet) -> None:
    session = empty_catalog
    _import(session, fixture, fixture.records)
    movie_id = _movie_id(session, "fx-003")  # Iron Monsoon

    movie = session.get_one(Movie, movie_id)
    assert (movie.title, movie.original_title, movie.original_language) == (
        "Iron Monsoon",
        "Inupa Varsham",
        "te",
    )
    assert set(
        session.scalars(select(MovieGenre.genre_slug).where(MovieGenre.movie_id == movie_id))
    ) == {"action", "thriller"}
    assert set(
        session.scalars(
            select(MovieSpokenLanguage.language_code).where(
                MovieSpokenLanguage.movie_id == movie_id
            )
        )
    ) == {"te", "hi"}
    countries = session.execute(
        select(MovieCountry.country_code, MovieCountry.kind, MovieCountry.release_date).where(
            MovieCountry.movie_id == movie_id
        )
    ).all()
    assert set(countries) == {
        ("IN", "production", None),
        ("IN", "release", date(2023, 1, 14)),
        ("AE", "release", date(2023, 1, 14)),
        ("US", "release", date(2023, 1, 15)),
    }
    metrics = session.execute(
        select(SourceMetric.source, SourceMetric.metric, SourceMetric.value).where(
            SourceMetric.movie_id == movie_id
        )
    ).all()
    assert set(metrics) == {
        ("fixture", "popularity", 77.9),
        ("fixture", "vote_average", 6.9),
        ("fixture", "vote_count", 5210),
    }


def test_importing_twice_creates_no_duplicates(empty_catalog: Session, fixture: FixtureSet) -> None:
    """The Phase 3 acceptance rule: re-running an import is safe."""
    session = empty_catalog
    _import(session, fixture, fixture.records)
    first_ids = set(session.scalars(select(Movie.id)))

    second = _import(session, fixture, fixture.records)

    assert (second.inserted, second.updated, second.skipped) == (0, 0, 30)
    assert set(session.scalars(select(Movie.id))) == first_ids  # same 30 movies, same ids
    assert _count(session, MovieGenre) == sum(len(r.genres) for r in fixture.records)
    assert _count(session, SourceMetric) == sum(len(r.metrics) for r in fixture.records)
    assert _count(session, ImportRun) == 2  # both runs are on record


def test_a_changed_movie_is_updated_in_place(empty_catalog: Session, fixture: FixtureSet) -> None:
    session = empty_catalog
    _import(session, fixture, fixture.records)
    movie_id = _movie_id(session, "fx-001")

    changed = replace(
        fixture.records[0],
        title="The Lantern Keeper (Restored)",
        genres=frozenset({"drama"}),
        metrics={"popularity": 50.0, "vote_count": 1840},
    )
    summary = _import(session, fixture, [changed, *fixture.records[1:]])

    assert (summary.inserted, summary.updated, summary.skipped) == (0, 1, 29)
    assert _movie_id(session, "fx-001") == movie_id  # same movie, not a new one
    session.expire_all()
    assert session.get_one(Movie, movie_id).title == "The Lantern Keeper (Restored)"
    assert set(
        session.scalars(select(MovieGenre.genre_slug).where(MovieGenre.movie_id == movie_id))
    ) == {"drama"}
    assert session.scalar(
        select(SourceMetric.value).where(
            SourceMetric.movie_id == movie_id, SourceMetric.metric == "popularity"
        )
    ) == pytest.approx(50.0)


def test_a_failed_import_writes_nothing_and_is_marked_failed(
    empty_catalog: Session, fixture: FixtureSet
) -> None:
    session = empty_catalog
    # Movie 3 breaks a database rule (full URLs are not allowed as poster paths).
    broken = replace(fixture.records[2], poster_path="https://evil.example/poster.jpg")

    with pytest.raises(IntegrityError, match="ck_movies_poster_path_format"):
        _import(session, fixture, [*fixture.records[:2], broken])

    assert _count(session, Movie) == 0  # movies 1 and 2 were rolled back too: all-or-nothing
    run = session.scalars(select(ImportRun)).one()
    assert run.status == "failed"
    assert run.finished_at is not None
    assert (run.inserted, run.updated, run.skipped) == (0, 0, 0)
