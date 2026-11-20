"""Fixture file validation: pure Python, no database."""

import json
from collections import Counter
from datetime import UTC, date, datetime
from importlib.resources import files
from typing import Any

import pytest

from catalog_service.importing.fixtures import FixtureError, load_fixture, parse_fixture
from catalog_service.vocabulary import load_vocabulary


def _bundled() -> dict[str, Any]:
    text = files("catalog_service").joinpath("fixtures", "movies.v1.json").read_text("utf-8")
    data: dict[str, Any] = json.loads(text)
    return data


def _problems(data: dict[str, Any]) -> list[str]:
    with pytest.raises(FixtureError) as caught:
        parse_fixture(json.dumps(data))
    return caught.value.problems


def test_bundled_fixture_is_valid_and_balanced() -> None:
    fixture = load_fixture()

    assert len(fixture.records) == 30
    languages = Counter(record.original_language for record in fixture.records)
    assert languages == {"te": 8, "hi": 8, "ta": 7, "en": 7}
    assert fixture.as_of == datetime(2026, 11, 20, tzinfo=UTC)
    assert "Fictional" in fixture.license_note


def test_every_vocabulary_genre_has_at_least_one_fixture_movie() -> None:
    used = {genre for record in load_fixture().records for genre in record.genres}

    assert used == set(load_vocabulary().genre_names)


def test_a_record_carries_every_field() -> None:
    first = load_fixture().records[0]

    assert first.external_id == "fx-001"
    assert first.title == "The Lantern Keeper"
    assert first.original_title == "Deepam Kaavali"
    assert first.release_date == date(2021, 3, 12)
    assert first.genres == {"drama", "family"}
    assert first.releases == {"IN": date(2021, 3, 12), "US": date(2021, 3, 13)}
    assert first.metrics == {"popularity": 41.2, "vote_average": 7.8, "vote_count": 1840}
    assert first.poster_path is None


def test_release_without_a_date_is_allowed() -> None:
    record = next(r for r in load_fixture().records if r.external_id == "fx-005")

    assert record.releases["SG"] is None


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda m: m.update(genres=["drama", "sci-fi"]), "fx-001: unknown genre 'sci-fi'"),
        (
            lambda m: m.update(original_language="xx", spoken_languages=["xx"]),
            [
                "fx-001: unknown original_language 'xx'",
                "fx-001: unknown spoken language 'xx'",
            ],
        ),
        (
            lambda m: m.update(spoken_languages=["en"]),
            "fx-001: original_language must also be in spoken_languages",
        ),
        (lambda m: m.update(production_countries=["FR"]), "fx-001: unknown country 'FR'"),
        (
            lambda m: m.update(genres=["drama", "drama"]),
            "fx-001: 'drama' listed twice in genres",
        ),
        (
            lambda m: m.update(releases=[{"country": "IN"}, {"country": "IN"}]),
            "fx-001: 'IN' listed twice in releases",
        ),
        (
            lambda m: m["metrics"].update({"Vote Count": 3}),
            "fx-001: bad metric name 'Vote Count' (lowercase letters and _)",
        ),
    ],
)
def test_meaning_problems_are_reported(change: Any, expected: str | list[str]) -> None:
    data = _bundled()
    change(data["movies"][0])

    assert _problems(data) == (expected if isinstance(expected, list) else [expected])


@pytest.mark.parametrize(
    ("change", "location"),
    [
        (lambda m: m.update(title=""), "movies.0.title"),
        (lambda m: m.update(id="movie-1"), "movies.0.id"),
        (lambda m: m.update(runtime_minutes=0), "movies.0.runtime_minutes"),
        (lambda m: m.update(genres=[]), "movies.0.genres"),
        (lambda m: m.update(release_date="12/03/2021"), "movies.0.release_date"),
        (lambda m: m["metrics"].update(popularity=-1), "movies.0.metrics.popularity"),
        (lambda m: m["metrics"].update(popularity=float("inf")), "movies.0.metrics.popularity"),
        (lambda m: m.update(genre=["drama"]), "movies.0.genre"),  # typo'd key is not ignored
        (lambda m: m.pop("original_language"), "movies.0.original_language"),
    ],
)
def test_shape_problems_are_reported_with_their_location(change: Any, location: str) -> None:
    data = _bundled()
    change(data["movies"][0])

    problems = _problems(data)

    assert len(problems) == 1 and problems[0].startswith(f"{location}: ")


def test_all_problems_are_reported_together() -> None:
    data = _bundled()
    data["movies"][1]["id"] = "fx-001"  # duplicate id
    data["movies"][2]["genres"] = ["sci-fi"]

    assert _problems(data) == ["fx-001: id used more than once", "fx-003: unknown genre 'sci-fi'"]


def test_a_file_without_a_licence_note_is_rejected() -> None:
    data = _bundled()
    data["license_note"] = "ok"

    assert _problems(data)[0].startswith("license_note: ")


def test_text_that_is_not_json_is_rejected() -> None:
    with pytest.raises(FixtureError) as caught:
        parse_fixture("{not json")

    assert caught.value.problems[0].startswith("(file): ")
