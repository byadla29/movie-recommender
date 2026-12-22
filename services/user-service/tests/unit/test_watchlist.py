"""Watchlist rules and request checks. No database, no catalog."""

import base64
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from user_service.domain.errors import DomainValidationError
from user_service.domain.watchlist import (
    MAX_CONTAINS_IDS,
    Position,
    decode_cursor,
    encode_cursor,
    parse_movie_ids,
)

AsUser = Callable[[str], dict[str, str]]
A, B = uuid.UUID(int=1), uuid.UUID(int=2)
MOVIE = "0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90"


def _b64(payload: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


# --- cursor ------------------------------------------------------------------------------


def test_cursor_round_trip_keeps_microseconds_and_timezone() -> None:
    position = Position(datetime(2026, 12, 21, 9, 30, 0, 123456, tzinfo=UTC), A)

    assert decode_cursor(encode_cursor(position)) == position


@pytest.mark.parametrize(
    "cursor",
    [
        "not base64 at all!",
        _b64(["a", "list"]),
        _b64({"a": "2026-12-21T09:30:00+00:00"}),  # no movie id
        _b64({"a": "yesterday", "m": str(A)}),
        _b64({"a": "2026-12-21T09:30:00", "m": str(A)}),  # no timezone
        _b64({"a": "2026-12-21T09:30:00+00:00", "m": 42}),
        _b64({"a": 1, "m": str(A)}),
    ],
)
def test_malformed_cursor_is_a_validation_error(cursor: str) -> None:
    with pytest.raises(DomainValidationError) as caught:
        decode_cursor(cursor)

    assert caught.value.errors[0].loc == ("query", "cursor")


# --- movie id lists ----------------------------------------------------------------------


def test_ids_keep_their_order_and_lose_duplicates_and_spaces() -> None:
    assert parse_movie_ids(f" {B}, {A},{B} ,") == [B, A]


def test_exactly_the_maximum_is_allowed() -> None:
    ids = ",".join(str(uuid.UUID(int=i)) for i in range(MAX_CONTAINS_IDS))

    assert len(parse_movie_ids(ids)) == MAX_CONTAINS_IDS


@pytest.mark.parametrize(
    ("raw", "error_type"),
    [
        ("", "too_short"),
        (" , ,", "too_short"),
        (f"{A},not-a-uuid", "uuid_parsing"),
        (",".join(str(uuid.UUID(int=i)) for i in range(MAX_CONTAINS_IDS + 1)), "too_long"),
    ],
)
def test_bad_id_lists_are_rejected(raw: str, error_type: str) -> None:
    with pytest.raises(DomainValidationError) as caught:
        parse_movie_ids(raw)

    assert caught.value.errors[0].type == error_type


# --- HTTP checks that happen before any database or catalog call ------------------------


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/v1/me/watchlist"),
        ("GET", f"/v1/me/watchlist/contains?movie_ids={MOVIE}"),
        ("PUT", f"/v1/me/watchlist/{MOVIE}"),
        ("DELETE", f"/v1/me/watchlist/{MOVIE}"),
    ],
)
def test_every_watchlist_endpoint_requires_a_token(
    client: TestClient, as_user: AsUser, method: str, url: str
) -> None:
    assert client.request(method, url).status_code == 401


@pytest.mark.parametrize(
    ("method", "url", "field"),
    [
        ("PUT", "/v1/me/watchlist/not-a-uuid", "movie_id"),
        ("DELETE", "/v1/me/watchlist/12345", "movie_id"),
        ("GET", "/v1/me/watchlist?limit=0", "limit"),
        ("GET", "/v1/me/watchlist?limit=101", "limit"),
        ("GET", "/v1/me/watchlist?cursor=garbage!", "cursor"),
        ("GET", "/v1/me/watchlist/contains", "movie_ids"),
        ("GET", "/v1/me/watchlist/contains?movie_ids=abc", "movie_ids"),
    ],
)
def test_bad_requests_are_422_problems(
    client: TestClient, as_user: AsUser, method: str, url: str, field: str
) -> None:
    response = client.request(method, url, headers=as_user("alice"))

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["errors"][0]["loc"][-1] == field
