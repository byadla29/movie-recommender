"""Read API shape and request validation, with the repository replaced by a fake (no DB)."""

import uuid
from collections.abc import Collection, Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from catalog_service.db import get_session
from catalog_service.domain.movies import MetricValue, MovieData
from catalog_service.repositories import movies as repo

NOW = datetime(2026, 11, 20, tzinfo=UTC)
LANTERN = MovieData(
    id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
    title="The Lantern Keeper",
    original_title="Deepam Kaavali",
    overview="A retired lighthouse keeper...",
    release_date=date(2021, 3, 12),
    release_year=2021,
    runtime_minutes=148,
    original_language="te",
    poster_path="/lantern.jpg",
    updated_at=NOW,
    genres=("drama", "family"),
    spoken_languages=("te",),
    production_countries=("IN",),
    releases=(("IN", date(2021, 3, 12)), ("US", None)),
    external_ids={"fixture": "fx-001"},
    metrics={
        ("fixture", "popularity"): MetricValue(41.2, NOW),
        ("fixture", "vote_average"): MetricValue(7.8, NOW),
        ("fixture", "vote_count"): MetricValue(1840, NOW),
    },
)
FERRY = MovieData(
    id=uuid.UUID("00000000-0000-4000-8000-000000000002"),
    title="The Last Ferry",
    original_title=None,
    overview=None,
    release_date=None,
    release_year=None,
    runtime_minutes=None,
    original_language="te",
    poster_path=None,
    updated_at=NOW,
)
UNKNOWN = uuid.UUID("00000000-0000-4000-8000-0000000000ff")
CATALOG = {LANTERN.id: LANTERN, FERRY.id: FERRY}


@pytest.fixture
def api(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    def fake_load(_: Session, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, MovieData]:
        return {i: CATALOG[i] for i in ids if i in CATALOG}

    def no_session() -> Iterator[None]:
        yield None

    monkeypatch.setattr(repo, "load_movies", fake_load)
    monkeypatch.setattr(repo, "genre_counts", lambda _: [repo.GenreCount("action", "Action", 0)])
    monkeypatch.setattr(
        repo,
        "language_counts",
        lambda _: [repo.LanguageCount("te", 2), repo.LanguageCount("xx", 1)],
    )
    app.dependency_overrides[get_session] = no_session
    with TestClient(app) as client:
        yield client


def test_movie_details(api: TestClient) -> None:
    response = api.get(f"/v1/movies/{LANTERN.id}")

    assert response.status_code == 200
    assert response.json() == {
        "id": str(LANTERN.id),
        "title": "The Lantern Keeper",
        "original_title": "Deepam Kaavali",
        "overview": "A retired lighthouse keeper...",
        "release_date": "2021-03-12",
        "release_year": 2021,
        "runtime_minutes": 148,
        "original_language": "te",
        "spoken_languages": ["te"],
        "genres": ["drama", "family"],
        "poster_url": "https://image.tmdb.org/t/p/w500/lantern.jpg",
        "popularity": {
            "value": 41.2,
            "metric": "popularity",
            "source": "fixture",
            "as_of": "2026-11-20T00:00:00Z",
        },
        "rating": {
            "mean": 7.8,
            "count": 1840,
            "source": "fixture",
            "as_of": "2026-11-20T00:00:00Z",
        },
        "production_countries": ["IN"],
        "releases": [
            {"country": "IN", "release_date": "2021-03-12"},
            {"country": "US", "release_date": None},
        ],
        "external_ids": {"fixture": "fx-001"},
        "updated_at": "2026-11-20T00:00:00Z",
    }


def test_movie_without_optional_data_has_nulls_and_empty_lists(api: TestClient) -> None:
    body = api.get(f"/v1/movies/{FERRY.id}").json()

    assert body["poster_url"] is None
    assert body["popularity"] is None and body["rating"] is None
    assert body["genres"] == [] and body["releases"] == []


def test_unknown_movie_is_404_problem(api: TestClient) -> None:
    response = api.get(f"/v1/movies/{UNKNOWN}")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == "Movie not found"


def test_malformed_movie_id_is_422(api: TestClient) -> None:
    response = api.get("/v1/movies/not-a-uuid")

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["path", "movie_id"]


def test_batch_get_keeps_order_reports_missing_and_drops_duplicates(api: TestClient) -> None:
    ids = [FERRY.id, UNKNOWN, LANTERN.id, FERRY.id]

    response = api.post("/v1/movies/batch-get", json={"ids": [str(i) for i in ids]})

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == [str(FERRY.id), str(LANTERN.id)]
    assert body["missing"] == [str(UNKNOWN)]
    # Cards use the smaller poster and carry no details-only fields.
    lantern = body["items"][1]
    assert lantern["poster_url"] == "https://image.tmdb.org/t/p/w342/lantern.jpg"
    assert "overview" not in lantern and "external_ids" not in lantern


@pytest.mark.parametrize(
    ("body", "where"),
    [
        ({"ids": []}, ["body", "ids"]),
        ({"ids": [str(uuid.uuid4()) for _ in range(101)]}, ["body", "ids"]),
        ({"ids": ["nope"]}, ["body", "ids", 0]),
        ({"ids": [str(UNKNOWN)], "fields": ["title"]}, ["body", "fields"]),
        ({}, ["body", "ids"]),
    ],
)
def test_batch_get_rejects_bad_requests(api: TestClient, body: Any, where: list[Any]) -> None:
    response = api.post("/v1/movies/batch-get", json=body)

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == where


def test_genres(api: TestClient) -> None:
    assert api.get("/v1/genres").json() == {
        "items": [{"slug": "action", "name": "Action", "movie_count": 0}]
    }


def test_languages_get_names_from_the_vocabulary(api: TestClient) -> None:
    items = api.get("/v1/languages").json()["items"]

    assert items == [
        {"code": "te", "name": "Telugu", "native_name": "తెలుగు", "movie_count": 2},
        {"code": "xx", "name": None, "native_name": None, "movie_count": 1},
    ]


def test_a_movie_known_only_by_its_year(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    year_only = replace(
        FERRY,
        release_year=2017,
        metrics={("wikidata", "sitelinks"): MetricValue(26, NOW)},
    )
    monkeypatch.setitem(CATALOG, FERRY.id, year_only)

    body = api.get(f"/v1/movies/{FERRY.id}").json()

    assert (body["release_date"], body["release_year"]) == (None, 2017)  # no invented day
    assert body["popularity"] == {
        "value": 26.0,
        "metric": "sitelinks",
        "source": "wikidata",
        "as_of": "2026-11-20T00:00:00Z",
    }
