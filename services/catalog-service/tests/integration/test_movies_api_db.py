"""Read API against the real Compose Postgres, with the 30 fixture movies loaded.

Run:  RUN_INTEGRATION=1 uv run pytest tests/integration
"""

import os
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, event, update
from sqlalchemy.orm import Session

from catalog_service.models import Movie

pytestmark = [
    pytest.mark.skipif(os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1"),
    pytest.mark.usefixtures("db_session_override"),
]


@pytest.fixture
def selects(connection: Connection) -> Iterator[list[str]]:
    """Every SELECT sent to Postgres while the test runs (to count queries)."""
    statements: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(connection, "before_cursor_execute", record)
    yield statements
    event.remove(connection, "before_cursor_execute", record)


def test_details_of_an_imported_movie(
    client: TestClient, fixture_movies: dict[str, uuid.UUID]
) -> None:
    response = client.get(f"/v1/movies/{fixture_movies['fx-003']}")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Iron Monsoon"
    assert body["genres"] == ["action", "thriller"]
    assert body["spoken_languages"] == ["hi", "te"]
    assert body["releases"] == [
        {"country": "AE", "release_date": "2023-01-14"},
        {"country": "IN", "release_date": "2023-01-14"},
        {"country": "US", "release_date": "2023-01-15"},
    ]
    assert body["production_countries"] == ["IN"]
    assert body["external_ids"] == {"fixture": "fx-003"}
    assert body["popularity"]["source"] == "fixture"  # labelled: fictional demo data
    assert body["rating"] == {
        "mean": 6.9,
        "count": 5210,
        "source": "fixture",
        "as_of": "2026-11-20T00:00:00Z",
    }
    assert body["poster_url"] is None  # fictional movies have no posters


def test_batch_get_costs_the_same_few_queries_for_one_or_thirty_movies(
    client: TestClient, fixture_movies: dict[str, uuid.UUID], selects: list[str]
) -> None:
    """No N+1: 6 SELECTs whether we ask for 1 movie or 30 (one-by-one would be 1 + 5 x 30)."""
    ids = [str(movie_id) for movie_id in fixture_movies.values()]

    selects.clear()
    one = client.post("/v1/movies/batch-get", json={"ids": ids[:1]})
    queries_for_one = len(selects)

    selects.clear()
    thirty = client.post("/v1/movies/batch-get", json={"ids": ids})
    queries_for_thirty = len(selects)

    assert one.status_code == thirty.status_code == 200
    assert len(thirty.json()["items"]) == 30
    assert [item["id"] for item in thirty.json()["items"]] == ids  # requested order
    assert queries_for_one == queries_for_thirty == 6


def test_adult_titles_are_invisible(
    client: TestClient, session: Session, fixture_movies: dict[str, uuid.UUID]
) -> None:
    hidden = fixture_movies["fx-001"]
    session.execute(update(Movie).where(Movie.id == hidden).values(adult=True))
    session.flush()

    assert client.get(f"/v1/movies/{hidden}").status_code == 404
    batch = client.post("/v1/movies/batch-get", json={"ids": [str(hidden)]}).json()
    assert batch == {"items": [], "missing": [str(hidden)]}
    telugu = next(i for i in client.get("/v1/languages").json()["items"] if i["code"] == "te")
    assert telugu["movie_count"] == 7  # 8 Telugu fixtures minus the hidden one


def test_genres_with_counts(client: TestClient, fixture_movies: dict[str, uuid.UUID]) -> None:
    items = client.get("/v1/genres").json()["items"]

    counts = {item["slug"]: item["movie_count"] for item in items}
    assert len(items) == 18
    assert [item["name"] for item in items] == sorted(item["name"] for item in items)
    assert counts["drama"] == 12
    assert counts["fantasy"] == 1 and counts["western"] == 1


def test_languages_present_in_the_catalog(
    client: TestClient, fixture_movies: dict[str, uuid.UUID]
) -> None:
    items = client.get("/v1/languages").json()["items"]

    assert [(i["code"], i["movie_count"]) for i in items] == [
        ("hi", 8),
        ("te", 8),
        ("en", 7),
        ("ta", 7),
    ]
    assert items[1]["name"] == "Telugu"
