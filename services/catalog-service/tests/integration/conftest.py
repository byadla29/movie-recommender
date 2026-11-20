"""Shared fixtures for tests against the real Compose Postgres.

Each test gets ONE connection with an open transaction that is ROLLED BACK at the end, so
these tests never leave data behind or change your local database. Postgres can even roll
back CREATE/DROP TABLE ("transactional DDL").
"""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from catalog_service.db import get_engine
from catalog_service.settings import get_settings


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


@pytest.fixture
def session(connection: Connection) -> Iterator[Session]:
    # Savepoints let a test hit an IntegrityError and keep using the outer transaction.
    with Session(bind=connection, join_transaction_mode="create_savepoint") as s:
        yield s
