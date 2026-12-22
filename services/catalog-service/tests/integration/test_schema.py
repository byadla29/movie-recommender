"""Catalog schema tests against the real Compose Postgres (inside rolled-back transactions).

Run:  RUN_INTEGRATION=1 uv run pytest tests/integration
"""

import os
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import CheckConstraint, Connection, delete, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from catalog_service.db import Base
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
from catalog_service.settings import get_settings

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1 to run"
)

CATALOG_TABLES = {
    "movies",
    "genres",
    "movie_genres",
    "movie_spoken_languages",
    "movie_countries",
    "external_ids",
    "source_metrics",
    "import_runs",
}
NOW = datetime(2026, 11, 20, tzinfo=UTC)


def alembic_config() -> Config:
    return Config(str(get_settings().alembic_ini_path))


def _movie(session: Session, **fields: object) -> Movie:
    values: dict[str, object] = {"title": "The Lantern Keeper", "original_language": "te"}
    values.update(fields)
    movie = Movie(**values)
    session.add(movie)
    session.flush()
    return movie


def _genre(session: Session, slug: str = "drama") -> None:
    if session.get(Genre, slug) is None:
        session.add(Genre(slug=slug, name=slug.title()))
        session.flush()


def test_models_and_migrations_agree(connection: Connection) -> None:
    """If someone edits models.py but forgets the migration (or vice versa), this fails."""
    differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)

    assert differences == []


def test_check_constraint_names_in_the_database_match_the_models(connection: Connection) -> None:
    """compare_metadata ignores CHECK constraints, so this guards their names.

    Found in step 3.5a: migration 0002 created every check as "ck_movies_ck_movies_..."
    (the naming convention prefixed full names a second time). 0003 renamed them.
    """
    expected = {
        (table.name, str(constraint.name))
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    rows = connection.execute(
        text(
            "SELECT conrelid::regclass::text, conname FROM pg_constraint c "
            "JOIN pg_namespace n ON n.oid = c.connamespace "
            "WHERE contype = 'c' AND nspname = 'public'"
        )
    )
    actual = {(table, name) for table, name in rows}

    assert actual == expected


def _without_catalog_data(connection: Connection) -> None:
    """Empty the catalog inside the test's rolled-back transaction (the real rows come back).

    Downgrading below 0003 re-adds a CHECK that only knows tmdb/movielens/fixture, so it
    rightly fails while Wikidata rows exist. These tests are about the migrations, not the data.
    """
    connection.execute(delete(Movie))  # cascades to genres links, countries, ids, metrics
    connection.execute(delete(ImportRun))


def test_migration_downgrades_and_upgrades_cleanly(connection: Connection) -> None:
    config = alembic_config()
    config.attributes["connection"] = connection  # inside our rolled-back transaction
    _without_catalog_data(connection)

    command.downgrade(config, "0001")
    assert CATALOG_TABLES.isdisjoint(inspect(connection).get_table_names())

    command.upgrade(config, "head")
    assert set(inspect(connection).get_table_names()) >= CATALOG_TABLES


def test_trigram_extension_is_enabled_by_the_service_role(connection: Connection) -> None:
    # The service's own login (not a superuser) could enable it: a "trusted" extension.
    assert connection.scalar(text("SELECT extname FROM pg_extension WHERE extname = 'pg_trgm'"))
    similarity = connection.scalar(text("SELECT similarity('Baahubali', 'baahu')"))
    assert similarity is not None and similarity > 0.3


def test_search_words_are_generated_from_both_titles(session: Session) -> None:
    movie = _movie(session, title="Lantern Keeper", original_title="Deepam Kaavali")

    def matches(query: str) -> bool:
        return bool(
            session.scalar(
                select(func.count())
                .select_from(Movie)
                .where(Movie.id == movie.id)
                .where(Movie.search_tsv.op("@@")(func.plainto_tsquery("simple", query)))
            )
        )

    assert matches("lantern")
    assert matches("kaavali")  # original title counts too
    assert not matches("unrelated")


def test_deleting_a_movie_deletes_everything_about_it(session: Session) -> None:
    _genre(session)
    movie = _movie(session)
    session.add_all(
        [
            MovieGenre(movie_id=movie.id, genre_slug="drama"),
            MovieSpokenLanguage(movie_id=movie.id, language_code="te"),
            MovieCountry(
                movie_id=movie.id, country_code="IN", kind="release", release_date=date(2024, 1, 12)
            ),
            # A random id: the real "fx-001" may already be in your database (step 3.2).
            ExternalId(source="fixture", external_id=f"test-{uuid.uuid4().hex}", movie_id=movie.id),
            SourceMetric(
                movie_id=movie.id, source="fixture", metric="popularity", value=12.5, as_of=NOW
            ),
        ]
    )
    session.flush()
    movie_id = movie.id
    session.expunge_all()

    session.execute(delete(Movie).where(Movie.id == movie_id))  # plain SQL: Postgres cascades

    for model in (MovieGenre, MovieSpokenLanguage, MovieCountry, ExternalId, SourceMetric):
        count = session.scalar(
            select(func.count()).select_from(model).where(model.movie_id == movie_id)
        )
        assert count == 0, model.__tablename__


def test_a_genre_still_used_by_a_movie_cannot_be_deleted(session: Session) -> None:
    _genre(session, "thriller")
    movie = _movie(session)
    session.add(MovieGenre(movie_id=movie.id, genre_slug="thriller"))
    session.flush()

    with pytest.raises(IntegrityError, match="fk_movie_genres_genre_slug_genres"):
        session.execute(delete(Genre).where(Genre.slug == "thriller"))


def _unused_tmdb_id() -> str:
    # Never a real TMDB id, so it can't clash with movies imported into your database.
    return f"test-{uuid.uuid4().hex}"


def test_an_external_id_belongs_to_one_movie_only(session: Session) -> None:
    first, second = _movie(session), _movie(session, title="Another Film")
    shared = _unused_tmdb_id()
    session.add(ExternalId(source="tmdb", external_id=shared, movie_id=first.id))
    session.flush()

    session.add(ExternalId(source="tmdb", external_id=shared, movie_id=second.id))
    with pytest.raises(IntegrityError, match="pk_external_ids"):
        session.flush()


def test_a_movie_has_at_most_one_id_per_source(session: Session) -> None:
    movie = _movie(session)
    session.add(ExternalId(source="tmdb", external_id=_unused_tmdb_id(), movie_id=movie.id))
    session.flush()

    session.add(ExternalId(source="tmdb", external_id=_unused_tmdb_id(), movie_id=movie.id))
    with pytest.raises(IntegrityError, match="uq_external_ids_movie_id_source"):
        session.flush()


BadRow = Callable[[uuid.UUID], object]


@pytest.mark.parametrize(
    ("description", "build"),
    [
        ("empty title", lambda _: Movie(title="")),
        ("zero runtime", lambda _: Movie(title="x", runtime_minutes=0)),
        ("language name instead of code", lambda _: Movie(title="x", original_language="TE")),
        (
            "full URL as poster path",
            lambda _: Movie(title="x", poster_path="https://evil.example/a.jpg"),
        ),
        (
            "unknown country kind",
            lambda m: MovieCountry(movie_id=m, country_code="IN", kind="filming"),
        ),
        (
            "release date on a production country",
            lambda m: MovieCountry(
                movie_id=m, country_code="IN", kind="production", release_date=date(2024, 1, 1)
            ),
        ),
        (
            "lowercase country",
            lambda m: MovieCountry(movie_id=m, country_code="in", kind="release"),
        ),
        ("unknown id source", lambda m: ExternalId(source="netflix", external_id="1", movie_id=m)),
        (
            "NaN metric",
            lambda m: SourceMetric(
                movie_id=m, source="tmdb", metric="popularity", value=float("nan"), as_of=NOW
            ),
        ),
        (
            "infinite metric",
            lambda m: SourceMetric(
                movie_id=m, source="tmdb", metric="popularity", value=float("inf"), as_of=NOW
            ),
        ),
        (
            "metric name with spaces",
            lambda m: SourceMetric(
                movie_id=m, source="tmdb", metric="vote count", value=1, as_of=NOW
            ),
        ),
        ("import without a licence note", lambda _: ImportRun(source="tmdb", license_note="")),
        (
            "finished import still 'running'",
            lambda _: ImportRun(source="tmdb", license_note="TMDB terms reviewed", finished_at=NOW),
        ),
        (
            "succeeded import without finish time",
            lambda _: ImportRun(
                source="tmdb", license_note="TMDB terms reviewed", status="succeeded"
            ),
        ),
    ],
)
def test_database_rejects_invalid_rows(session: Session, description: str, build: BadRow) -> None:
    movie = _movie(session)

    session.add(build(movie.id))  # type: ignore[arg-type]
    with pytest.raises(IntegrityError, match="violates check constraint"):
        session.flush()


def test_a_finished_import_run_is_accepted(session: Session) -> None:
    run = ImportRun(
        source="fixture", license_note="Fictional data created by this project", status="running"
    )
    session.add(run)
    session.flush()

    run.status, run.finished_at, run.inserted = "succeeded", datetime.now(UTC), 30
    session.flush()
    session.refresh(run)

    assert run.status == "succeeded" and run.inserted == 30


def test_migration_0003_fills_the_year_from_existing_dates(connection: Connection) -> None:
    config = alembic_config()
    config.attributes["connection"] = connection
    _without_catalog_data(connection)
    command.downgrade(config, "0002")
    movie_id = connection.scalar(
        text(
            "INSERT INTO movies (title, release_date) VALUES ('Old Row', DATE '2016-09-23') "
            "RETURNING id"
        )
    )

    command.upgrade(config, "0003")

    year = connection.scalar(
        text("SELECT release_year FROM movies WHERE id = :id"), {"id": movie_id}
    )
    assert year == 2016


@pytest.mark.parametrize(
    ("description", "fields"),
    [
        ("year disagrees with the date", {"release_date": date(2015, 7, 10), "release_year": 2014}),
        ("date without its year", {"release_date": date(2015, 7, 10), "release_year": None}),
        ("year before cinema", {"release_year": 1700}),
    ],
)
def test_release_year_rules(session: Session, description: str, fields: dict[str, object]) -> None:
    session.add(Movie(title="x", **fields))

    with pytest.raises(IntegrityError, match="ck_movies_release_year"):
        session.flush()


def test_a_year_without_a_day_is_allowed(session: Session) -> None:
    movie = _movie(session, release_year=2015)

    assert movie.release_date is None and movie.release_year == 2015


def test_wikidata_is_an_allowed_source(session: Session) -> None:
    movie = _movie(session)
    session.add_all(
        [
            SourceMetric(
                movie_id=movie.id, source="wikidata", metric="sitelinks", value=48, as_of=NOW
            ),
            ExternalId(
                source="wikidata", external_id=f"Q-test-{uuid.uuid4().hex[:8]}", movie_id=movie.id
            ),
            ImportRun(source="wikidata", license_note="Wikidata, CC0 1.0"),
        ]
    )

    session.flush()  # no check constraint fails
