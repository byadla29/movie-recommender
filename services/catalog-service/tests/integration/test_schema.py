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
from sqlalchemy import Connection, delete, func, inspect, select, text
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


def test_migration_downgrades_and_upgrades_cleanly(connection: Connection) -> None:
    config = alembic_config()
    config.attributes["connection"] = connection  # inside our rolled-back transaction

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
