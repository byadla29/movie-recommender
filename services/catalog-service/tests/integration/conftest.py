"""Shared fixtures for tests against the real Compose Postgres.

Each test gets ONE connection with an open transaction that is ROLLED BACK at the end, so
these tests never leave data behind or change your local database. Postgres can even roll
back CREATE/DROP TABLE ("transactional DDL").
"""

import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import Connection, delete, select
from sqlalchemy.orm import Session

from catalog_service.db import get_engine, get_session
from catalog_service.importing.fixtures import load_fixture
from catalog_service.importing.runner import import_movies
from catalog_service.models import ExternalId, ImportRun, Movie
from catalog_service.settings import get_settings
from catalog_service.vocabulary import load_vocabulary


def alembic_config() -> Config:
    return Config(str(get_settings().alembic_ini_path))


@pytest.fixture
def migrated() -> None:
    command.upgrade(alembic_config(), "head")


@pytest.fixture
def connection(migrated: None) -> Iterator[Connection]:
    with get_engine().connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()


def _savepoint_session(connection: Connection) -> Session:
    # Savepoints let a test hit an IntegrityError and keep using the outer transaction, and
    # make session.commit() only release a SAVEPOINT inside it.
    return Session(bind=connection, join_transaction_mode="create_savepoint")


@pytest.fixture
def session(connection: Connection) -> Iterator[Session]:
    with _savepoint_session(connection) as s:
        yield s


@pytest.fixture
def db_session_override(app: FastAPI, connection: Connection) -> None:
    """Make every API request in the test use the rolled-back connection."""

    def override() -> Iterator[Session]:
        with _savepoint_session(connection) as s:
            yield s

    app.dependency_overrides[get_session] = override


@pytest.fixture
def fixture_movies(session: Session) -> dict[str, uuid.UUID]:
    """An empty catalog plus the 30 bundled fictional movies. {"fx-001": movie id, ...}

    The DELETE happens inside the test's transaction too, so your real data comes back.
    """
    session.execute(delete(Movie))
    session.execute(delete(ImportRun))
    fixture = load_fixture()
    import_movies(
        session,
        source="fixture",
        license_note=fixture.license_note,
        as_of=fixture.as_of,
        records=fixture.records,
        genre_names=load_vocabulary().genre_names,
    )
    rows = session.execute(select(ExternalId.external_id, ExternalId.movie_id)).all()
    return {external_id: movie_id for external_id, movie_id in rows}
