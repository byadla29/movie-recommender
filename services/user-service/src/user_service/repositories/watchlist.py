"""SQL for watchlist_items. Callers own the transaction (`with session.begin(): ...`)."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from user_service.domain.watchlist import Position
from user_service.models import User, WatchlistItem


@dataclass(frozen=True)
class StoredItem:
    movie_id: uuid.UUID
    added_at: datetime


def lock_user(session: Session, user_id: uuid.UUID) -> None:
    """Make concurrent adds by the same user wait for each other (SELECT ... FOR UPDATE).

    Without this, two adds at the same moment could both count 999 items and both insert,
    ending at 1,001. The lock lasts until the transaction ends; other users never wait.
    """
    session.execute(select(User.id).where(User.id == user_id).with_for_update())


def get_item(session: Session, user_id: uuid.UUID, movie_id: uuid.UUID) -> StoredItem | None:
    added_at = session.scalar(
        select(WatchlistItem.added_at).where(
            WatchlistItem.user_id == user_id, WatchlistItem.movie_id == movie_id
        )
    )
    return None if added_at is None else StoredItem(movie_id, added_at)


def count_items(session: Session, user_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count()).select_from(WatchlistItem).where(WatchlistItem.user_id == user_id)
        )
        or 0
    )


def add_item(session: Session, user_id: uuid.UUID, movie_id: uuid.UUID) -> StoredItem:
    """Insert, or keep the existing row (and its original added_at) if it is already there."""
    session.execute(
        pg_insert(WatchlistItem)
        .values(user_id=user_id, movie_id=movie_id)
        .on_conflict_do_nothing(index_elements=["user_id", "movie_id"])
    )
    stored = get_item(session, user_id, movie_id)
    assert stored is not None  # inserted now, or it was already there
    return stored


def remove_item(session: Session, user_id: uuid.UUID, movie_id: uuid.UUID) -> None:
    session.execute(
        delete(WatchlistItem).where(
            WatchlistItem.user_id == user_id, WatchlistItem.movie_id == movie_id
        )
    )


def list_page(
    session: Session, user_id: uuid.UUID, *, limit: int, after: Position | None
) -> list[StoredItem]:
    """Newest first. `after` = the last item of the previous page (exclusive)."""
    query = (
        select(WatchlistItem.movie_id, WatchlistItem.added_at)
        .where(WatchlistItem.user_id == user_id)
        .order_by(WatchlistItem.added_at.desc(), WatchlistItem.movie_id.desc())
        .limit(limit)
    )
    if after is not None:
        # Row comparison: (a, m) < (a0, m0) means "a < a0, or a = a0 and m < m0", which is
        # exactly "comes after it" in newest-first order, and the index can answer it.
        query = query.where(
            tuple_(WatchlistItem.added_at, WatchlistItem.movie_id)
            < tuple_(after.added_at, after.movie_id)
        )
    return [StoredItem(movie_id, added_at) for movie_id, added_at in session.execute(query)]


def present_ids(
    session: Session, user_id: uuid.UUID, movie_ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(WatchlistItem.movie_id).where(
                WatchlistItem.user_id == user_id, WatchlistItem.movie_id.in_(movie_ids)
            )
        )
    )
