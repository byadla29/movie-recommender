"""Watchlist endpoints against the real Postgres (rolled-back transaction) and a FAKE catalog.

The catalog is faked so each test decides what it "knows" and whether it is reachable.
The real HTTP call is covered by tests/unit/test_catalog_client.py and the Docker check.
"""

import os
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from user_service.catalog_client import CatalogUnavailable, get_catalog_client
from user_service.domain.watchlist import MAX_WATCHLIST_ITEMS
from user_service.models import User, WatchlistItem
from user_service.repositories.users import get_or_create_user_id

pytestmark = [
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1 to run"
    ),
    pytest.mark.usefixtures("db_session_override"),
]

AsUser = Callable[[str], dict[str, str]]
LIST = "/v1/me/watchlist"
BAAHUBALI, RRR, DANGAL = (uuid.uuid4() for _ in range(3))
UNKNOWN = uuid.uuid4()


class FakeCatalog:
    def __init__(self) -> None:
        self.known = {BAAHUBALI, RRR, DANGAL}
        self.down = False
        self.calls = 0

    def movie_exists(self, movie_id: uuid.UUID) -> bool:
        self.calls += 1
        if self.down:
            raise CatalogUnavailable("fake outage")
        return movie_id in self.known


@pytest.fixture
def catalog(app: FastAPI) -> FakeCatalog:
    fake = FakeCatalog()
    app.dependency_overrides[get_catalog_client] = lambda: fake
    return fake


def _item_url(movie_id: uuid.UUID) -> str:
    return f"{LIST}/{movie_id}"


def _saved(client: TestClient, headers: dict[str, str]) -> list[str]:
    return [item["movie_id"] for item in client.get(LIST, headers=headers).json()["items"]]


def _user_exists(session: Session, sub: str) -> bool:
    return bool(session.scalar(select(func.count()).where(User.user_sub == sub)))


# --- adding -----------------------------------------------------------------------------


def test_add_then_add_again(client: TestClient, as_user: AsUser, catalog: FakeCatalog) -> None:
    first = client.put(_item_url(BAAHUBALI), headers=as_user("alice"))
    again = client.put(_item_url(BAAHUBALI), headers=as_user("alice"))

    assert first.status_code == 201 and again.status_code == 200
    assert first.json() == again.json()  # same movie, same first added_at
    assert first.json()["movie_id"] == str(BAAHUBALI)
    assert catalog.calls == 1  # the repeat never asked the catalog
    assert _saved(client, as_user("alice")) == [str(BAAHUBALI)]


def test_unknown_movie_is_404_and_leaves_no_trace(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog, session: Session
) -> None:
    response = client.put(_item_url(UNKNOWN), headers=as_user("alice"))

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert not _user_exists(session, "alice")  # not even a user row was created


def test_catalog_down_means_503_and_nothing_saved(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog
) -> None:
    catalog.down = True

    response = client.put(_item_url(RRR), headers=as_user("alice"))

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert _saved(client, as_user("alice")) == []


def test_catalog_down_does_not_block_reading_removing_or_re_adding(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog
) -> None:
    client.put(_item_url(RRR), headers=as_user("alice"))
    client.put(_item_url(DANGAL), headers=as_user("alice"))
    catalog.down = True

    assert client.put(_item_url(RRR), headers=as_user("alice")).status_code == 200
    assert client.delete(_item_url(DANGAL), headers=as_user("alice")).status_code == 204
    assert _saved(client, as_user("alice")) == [str(RRR)]


def test_full_watchlist_is_409_without_asking_the_catalog(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog, session: Session
) -> None:
    user_id = get_or_create_user_id(session, "alice")
    session.execute(
        insert(WatchlistItem),
        [{"user_id": user_id, "movie_id": uuid.uuid4()} for _ in range(MAX_WATCHLIST_ITEMS)],
    )

    response = client.put(_item_url(BAAHUBALI), headers=as_user("alice"))

    assert response.status_code == 409
    assert catalog.calls == 0


# --- listing and paging -----------------------------------------------------------------


def test_list_is_newest_first_and_pages_without_repeats(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog, session: Session
) -> None:
    user_id = get_or_create_user_id(session, "alice")
    base = datetime(2026, 12, 1, tzinfo=UTC)
    # Five items; two pairs share a timestamp, so movie_id must break the tie.
    stamps = [base, base + timedelta(hours=1), base + timedelta(hours=1), base, base]
    items = [(uuid.uuid4(), stamp) for stamp in stamps]
    session.execute(
        insert(WatchlistItem),
        [{"user_id": user_id, "movie_id": m, "added_at": a} for m, a in items],
    )
    expected = [str(m) for m, _ in sorted(items, key=lambda i: (i[1], i[0]), reverse=True)]

    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, str | int] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        body = client.get(LIST, params=params, headers=as_user("alice")).json()
        seen += [item["movie_id"] for item in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert seen == expected  # every item once, newest first
    assert pages == 3  # 2 + 2 + 1


def test_empty_list_for_someone_who_never_saved_anything(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog, session: Session
) -> None:
    response = client.get(LIST, headers=as_user("newcomer"))

    assert response.json() == {"items": [], "next_cursor": None}
    assert not _user_exists(session, "newcomer")  # reading creates nothing


def test_contains_answers_in_the_order_asked(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog
) -> None:
    client.put(_item_url(BAAHUBALI), headers=as_user("alice"))
    client.put(_item_url(DANGAL), headers=as_user("alice"))

    response = client.get(
        f"{LIST}/contains",
        params={"movie_ids": f"{DANGAL},{RRR},{BAAHUBALI}"},
        headers=as_user("alice"),
    )

    assert response.json() == {"movie_ids": [str(DANGAL), str(BAAHUBALI)]}


# --- removing, ownership, account deletion ----------------------------------------------


def test_remove_is_idempotent(client: TestClient, as_user: AsUser, catalog: FakeCatalog) -> None:
    client.put(_item_url(RRR), headers=as_user("alice"))

    assert client.delete(_item_url(RRR), headers=as_user("alice")).status_code == 204
    assert client.delete(_item_url(RRR), headers=as_user("alice")).status_code == 204
    assert client.delete(_item_url(UNKNOWN), headers=as_user("nobody")).status_code == 204
    assert _saved(client, as_user("alice")) == []


def test_one_user_cannot_see_or_change_another_users_watchlist(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog
) -> None:
    client.put(_item_url(BAAHUBALI), headers=as_user("alice"))

    assert _saved(client, as_user("bob")) == []
    contains = client.get(
        f"{LIST}/contains", params={"movie_ids": str(BAAHUBALI)}, headers=as_user("bob")
    )
    assert contains.json() == {"movie_ids": []}
    client.delete(_item_url(BAAHUBALI), headers=as_user("bob"))  # removes from BOB's list only
    assert _saved(client, as_user("alice")) == [str(BAAHUBALI)]


def test_deleting_the_account_deletes_the_watchlist(
    client: TestClient, as_user: AsUser, catalog: FakeCatalog, session: Session
) -> None:
    client.put(_item_url(BAAHUBALI), headers=as_user("alice"))
    client.put(_item_url(RRR), headers=as_user("alice"))

    assert client.delete("/v1/me", headers=as_user("alice")).status_code == 204

    # BAAHUBALI and RRR are random ids made for this test run, so only alice ever saved them.
    remaining = session.scalar(
        select(func.count())
        .select_from(WatchlistItem)
        .where(WatchlistItem.movie_id.in_([BAAHUBALI, RRR]))
    )
    assert remaining == 0
    assert not _user_exists(session, "alice")
