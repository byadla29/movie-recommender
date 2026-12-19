"""GET /v1/movies request handling, with the database replaced by fakes."""

import uuid
from collections.abc import Collection, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from catalog_service.db import get_session
from catalog_service.domain.movies import MovieData
from catalog_service.domain.search import Position, SearchFilters, Sort, encode_cursor
from catalog_service.repositories import movies as repo
from catalog_service.repositories import search as search_repo

NOW = datetime(2026, 11, 20, tzinfo=UTC)
IDS = [uuid.UUID(int=i) for i in range(1, 6)]


def _movie(movie_id: uuid.UUID) -> MovieData:
    return MovieData(
        id=movie_id,
        title=f"Movie {movie_id.int}",
        original_title=None,
        overview=None,
        release_date=None,
        release_year=None,
        runtime_minutes=None,
        original_language="te",
        poster_path=None,
        updated_at=NOW,
    )


class FakeSearch:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        _: Session,
        filters: SearchFilters,
        sort: Sort,
        limit: int,
        after: Position | None,
    ) -> list[tuple[uuid.UUID, float]]:
        self.calls.append({"filters": filters, "sort": sort, "limit": limit, "after": after})
        return [(movie_id, 100.0 - n) for n, movie_id in enumerate(IDS)][:limit]


@pytest.fixture
def fake_search(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeSearch:
    fake = FakeSearch()

    def load(_: Session, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, MovieData]:
        return {i: _movie(i) for i in ids}

    def no_session() -> Iterator[None]:
        yield None

    monkeypatch.setattr(search_repo, "search_page", fake)
    monkeypatch.setattr(repo, "load_movies", load)
    app.dependency_overrides[get_session] = no_session
    return fake


@pytest.fixture
def api(app: FastAPI, fake_search: FakeSearch) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def test_a_full_page_has_a_next_cursor(api: TestClient, fake_search: FakeSearch) -> None:
    body = api.get("/v1/movies?limit=2").json()

    assert [item["title"] for item in body["items"]] == ["Movie 1", "Movie 2"]
    assert fake_search.calls[0]["limit"] == 3  # one extra row = "is there more?"
    assert body["next_cursor"] == encode_cursor(
        Position(key=99.0, id=IDS[1]), SearchFilters(), Sort.POPULARITY
    )


def test_the_last_page_has_no_next_cursor(api: TestClient) -> None:
    body = api.get("/v1/movies?limit=5").json()

    assert len(body["items"]) == 5 and body["next_cursor"] is None


def test_next_cursor_is_passed_back_as_a_position(api: TestClient, fake_search: FakeSearch) -> None:
    cursor = api.get("/v1/movies?language=te&limit=2").json()["next_cursor"]

    api.get(f"/v1/movies?language=te&limit=2&cursor={cursor}")

    assert fake_search.calls[1]["after"] == Position(key=99.0, id=IDS[1])


def test_filters_are_normalised(api: TestClient, fake_search: FakeSearch) -> None:
    api.get(
        "/v1/movies?q=%20ferry%20&genre=drama&genre=comedy&genre=drama&language=te&year_to=2020"
    )

    call = fake_search.calls[0]
    assert call["filters"] == SearchFilters(
        q="ferry", genres=("comedy", "drama"), languages=("te",), year_to=2020
    )
    assert call["sort"] is Sort.RELEVANCE  # default with q


@pytest.mark.parametrize(
    ("query", "location"),
    [
        ("genres=drama", ["query", "genres"]),  # typo'd parameter name
        ("genre=sci-fi", ["query", "genre", 0]),  # our slug is science-fiction
        ("language=Telugu", ["query", "language", 0]),
        ("country=in", ["query", "country", 0]),
        ("year_from=2020&year_to=2010", ["query"]),
        ("year_from=1500", ["query", "year_from"]),
        ("sort=relevance", ["query"]),  # relevance needs q
        ("sort=random", ["query", "sort"]),
        ("limit=0", ["query", "limit"]),
        ("limit=101", ["query", "limit"]),
        ("q=" + "x" * 101, ["query", "q"]),
        ("q=%20%20", ["query", "q"]),  # only spaces
        ("cursor=garbage", ["query", "cursor"]),
    ],
)
def test_bad_requests_are_422_with_a_location(
    api: TestClient, fake_search: FakeSearch, query: str, location: list[Any]
) -> None:
    response = api.get(f"/v1/movies?{query}")

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["errors"][0]["loc"] == location
    assert fake_search.calls == []  # rejected before touching the database


def test_a_cursor_cannot_be_reused_with_other_filters(api: TestClient) -> None:
    cursor = api.get("/v1/movies?genre=drama&limit=2").json()["next_cursor"]

    response = api.get(f"/v1/movies?genre=comedy&limit=2&cursor={cursor}")

    assert response.status_code == 422
    assert "different search" in response.json()["errors"][0]["msg"]
