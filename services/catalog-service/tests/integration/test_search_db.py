"""GET /v1/movies against the real Compose Postgres, on the 30 fixture movies.

Expected orders are computed from the fixture file in Python, independently of the SQL.

Run:  RUN_INTEGRATION=1 uv run pytest tests/integration
"""

import os
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from catalog_service.importing.fixtures import load_fixture
from catalog_service.importing.records import MovieRecord
from catalog_service.models import Movie, SourceMetric

pytestmark = [
    pytest.mark.skipif(os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1"),
    pytest.mark.usefixtures("db_session_override"),
]

RECORDS = load_fixture().records


def _titles(client: TestClient, query: str) -> list[str]:
    response = client.get(f"/v1/movies?{query}")
    assert response.status_code == 200, response.json()
    return [item["title"] for item in response.json()["items"]]


def _all_pages(client: TestClient, query: str, limit: int) -> list[str]:
    """Follow next_cursor to the end; return every title in the order received."""
    titles: list[str] = []
    cursor = None
    for _ in range(50):
        suffix = f"&cursor={cursor}" if cursor else ""
        body = client.get(f"/v1/movies?{query}&limit={limit}{suffix}").json()
        titles += [item["title"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            return titles
    raise AssertionError("pagination never ended")


def _expected(key: Any, records: list[MovieRecord] = RECORDS) -> list[str]:
    """Best-first by key (None last). Only for keys without ties: ties are broken by movie
    id, which is random per test run."""
    with_key = [r for r in records if key(r) is not None]
    without = [r for r in records if key(r) is None]
    return [r.title for r in sorted(with_key, key=key, reverse=True)] + [r.title for r in without]


def _keys_in_order(titles: list[str], key: Any) -> list[Any]:
    by_title = {r.title: key(r) for r in RECORDS}
    return [by_title[title] for title in titles]


@pytest.mark.parametrize(
    ("q", "first"),
    [
        ("lantrn", "The Lantern Keeper"),  # typo
        ("lantern keper", "The Lantern Keeper"),  # typo in the 2nd word
        ("LANTERN", "The Lantern Keeper"),  # case doesn't matter
        ("lant", "The Lantern Keeper"),  # word prefix, as typed so far
        ("monsoon", "Iron Monsoon"),  # more of the title matches than "Monsoon Express"
        ("kaavali", "The Lantern Keeper"),  # original title "Deepam Kaavali"
        ("signal", "Signal Lost"),
    ],
)
def test_text_search_finds_the_movie_first(
    client: TestClient, fixture_movies: dict[str, uuid.UUID], q: str, first: str
) -> None:
    assert _titles(client, f"q={q}")[0] == first


def test_text_search_does_not_return_unrelated_titles(
    client: TestClient, fixture_movies: dict[str, uuid.UUID]
) -> None:
    assert _titles(client, "q=lantrn") == ["The Lantern Keeper"]
    assert _titles(client, "q=zebra") == []
    assert _titles(client, "q=%3F%21") == []  # "?!": nothing searchable


def test_filters_combine_with_and_values_with_or(
    client: TestClient, fixture_movies: dict[str, uuid.UUID]
) -> None:
    expected = {
        r.title
        for r in RECORDS
        if r.original_language in {"te", "ta"} and {"horror", "mystery"} & r.genres
    }

    got = _titles(client, "language=te&language=ta&genre=horror&genre=mystery&limit=100")

    assert set(got) == expected and len(got) == len(expected) == 3


def test_country_means_released_there(
    client: TestClient, fixture_movies: dict[str, uuid.UUID]
) -> None:
    expected = {r.title for r in RECORDS if "AE" in r.releases}

    assert (
        set(_titles(client, "country=AE&limit=100"))
        == expected
        == {
            "Iron Monsoon",
            "Monsoon Express",
        }
    )


def test_year_range_is_inclusive(client: TestClient, fixture_movies: dict[str, uuid.UUID]) -> None:
    expected = {r.title for r in RECORDS if r.release_date and 2019 <= r.release_date.year <= 2020}

    assert set(_titles(client, "year_from=2019&year_to=2020&limit=100")) == expected


@pytest.mark.parametrize(
    ("sort", "key"),
    [
        ("popularity", lambda r: r.metrics.get("popularity")),
        ("release_date", lambda r: r.release_date),
        ("rating", lambda r: r.metrics.get("vote_average")),  # all fixtures have >= 50 votes
    ],
)
def test_every_sort_pages_through_all_movies_without_repeats(
    client: TestClient, fixture_movies: dict[str, uuid.UUID], sort: str, key: Any
) -> None:
    titles = _all_pages(client, f"sort={sort}", limit=7)  # 5 pages: 7+7+7+7+2

    assert len(titles) == len(set(titles)) == 30  # every movie once: no repeats, no gaps
    keys = _keys_in_order(titles, key)
    assert keys == sorted(keys, reverse=True)  # never goes up (ratings have ties: 7.0 x3)


def test_relevance_pages_through_every_match(
    client: TestClient, fixture_movies: dict[str, uuid.UUID]
) -> None:
    one_page = _titles(client, "q=the&limit=100")

    assert _all_pages(client, "q=the", limit=3) == one_page
    assert len(one_page) >= 10


def test_ratings_from_few_votes_are_sorted_last(
    client: TestClient, session: Session, fixture_movies: dict[str, uuid.UUID]
) -> None:
    best = max(RECORDS, key=lambda r: r.metrics["vote_average"])  # The Salt Weaver, 8.1
    session.execute(
        update(SourceMetric)
        .where(SourceMetric.movie_id == fixture_movies[best.external_id])
        .where(SourceMetric.metric == "vote_count")
        .values(value=12)
    )
    session.flush()

    titles = _all_pages(client, "sort=rating", limit=10)

    assert titles[-1] == best.title  # 8.1 from 12 votes doesn't outrank 7.9 from 1,410
    assert len(titles) == 30  # still listed, just not ranked


def test_a_new_movie_does_not_cause_repeats_on_the_next_page(
    client: TestClient, session: Session, fixture_movies: dict[str, uuid.UUID]
) -> None:
    """With OFFSET paging, an insert at the top pushes the 10th movie onto page 2 as well."""
    first = client.get("/v1/movies?sort=popularity&limit=10").json()

    # A new movie appears at the very top while the user is reading page 1.
    newcomer = Movie(title="Overnight Sensation", original_language="en")
    session.add(newcomer)
    session.flush()
    session.add(
        SourceMetric(
            movie_id=newcomer.id,
            source="fixture",
            metric="popularity",
            value=999.0,
            as_of=load_fixture().as_of,
        )
    )
    session.flush()

    second = client.get(f"/v1/movies?sort=popularity&limit=10&cursor={first['next_cursor']}")
    first_titles = {item["title"] for item in first["items"]}
    second_titles = [item["title"] for item in second.json()["items"]]

    assert first_titles.isdisjoint(second_titles)
    assert second_titles == _expected(lambda r: r.metrics["popularity"])[10:20]


def test_adult_titles_never_appear_in_search(
    client: TestClient, session: Session, fixture_movies: dict[str, uuid.UUID]
) -> None:
    session.execute(update(Movie).where(Movie.id == fixture_movies["fx-004"]).values(adult=True))
    session.flush()

    assert _titles(client, "q=ferry") == []
    assert "The Last Ferry" not in _all_pages(client, "sort=popularity", limit=50)


@pytest.mark.parametrize("q", ["దీపం", "దీప", "కావలి"])  # whole word, prefix, second word
def test_search_in_telugu_script(
    client: TestClient, session: Session, fixture_movies: dict[str, uuid.UUID], q: str
) -> None:
    session.execute(
        update(Movie)
        .where(Movie.id == fixture_movies["fx-001"])
        .values(original_title="దీపం కావలి")  # "Deepam Kaavali" in Telugu script
    )
    session.flush()

    assert _titles(client, f"q={q}") == ["The Lantern Keeper"]


def test_a_film_known_only_by_its_year_is_filtered_and_sorted_by_that_year(
    client: TestClient, session: Session, fixture_movies: dict[str, uuid.UUID]
) -> None:
    # The Salt Weaver: we now pretend only its year (2018) is known.
    session.execute(
        update(Movie)
        .where(Movie.id == fixture_movies["fx-017"])
        .values(release_date=None, release_year=2018)
    )
    session.flush()

    assert "The Salt Weaver" in _titles(client, "year_from=2018&year_to=2018&limit=100")
    assert "The Salt Weaver" not in _titles(client, "year_from=2019&limit=100")
    newest = _all_pages(client, "sort=release_date", limit=30)
    in_2018 = [t for t in newest if t in {"The Salt Weaver", "Brothers of the Red Soil"}]
    # Brothers of the Red Soil: 2018-04-20 (exact). Year-only sorts as 1 Jan, so after it.
    assert in_2018 == ["Brothers of the Red Soil", "The Salt Weaver"]
