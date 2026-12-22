"""Search text -> tsquery, cursors, default sort. Pure Python, no database."""

import base64
import json
import uuid
from datetime import date

import pytest

from catalog_service.domain.search import (
    InvalidCursor,
    Position,
    SearchFilters,
    Sort,
    decode_cursor,
    default_sort,
    encode_cursor,
    prefix_tsquery,
)

MOVIE = uuid.UUID("00000000-0000-4000-8000-000000000001")
DRAMA = SearchFilters(genres=("drama",))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Lantern kee", "lantern:* & kee:*"),
        ("  iron   MONSOON ", "iron:* & monsoon:*"),
        ("rock'n'roll", "rock:* & n:* & roll:*"),
        # tsquery operators typed by a user are dropped, never interpreted
        ("salt | !weaver & (x)", "salt:* & weaver:* & x:*"),
        # Indic scripts: vowel signs are part of the word (regex \w would split them off)
        ("తెలుగు", "తెలుగు:*"),  # Telugu
        ("దీపం కావలి", "దీపం:* & కావలి:*"),  # Telugu, two words
        ("हिन्दी", "हिन्दी:*"),  # Hindi (Devanagari)
        ("தமிழ்", "தமிழ்:*"),  # Tamil
        ("?!", None),
        ("", None),
    ],
)
def test_prefix_tsquery(text: str, expected: str | None) -> None:
    assert prefix_tsquery(text) == expected


def test_prefix_tsquery_keeps_at_most_eight_words() -> None:
    query = prefix_tsquery("a b c d e f g h i j")

    assert query is not None and query.count(":*") == 8


def test_default_sort_is_relevance_only_when_searching_text() -> None:
    assert default_sort(SearchFilters(q="ferry")) is Sort.RELEVANCE
    assert default_sort(DRAMA) is Sort.POPULARITY


@pytest.mark.parametrize(
    ("sort", "key"),
    [
        (Sort.POPULARITY, 41.2),
        (Sort.RELEVANCE, 2.6666666865348816),  # float survives the round trip exactly
        (Sort.RELEASE_DATE, date(2021, 3, 12)),
        (Sort.RATING, None),  # the NULL tail
    ],
)
def test_cursor_round_trip(sort: Sort, key: float | date | None) -> None:
    position = Position(key=key, id=MOVIE)

    cursor = encode_cursor(position, DRAMA, sort)

    assert decode_cursor(cursor, DRAMA, sort) == position
    assert "=" not in cursor  # URL-friendly


def test_cursor_from_another_search_is_rejected() -> None:
    cursor = encode_cursor(Position(key=41.2, id=MOVIE), DRAMA, Sort.POPULARITY)

    with pytest.raises(InvalidCursor, match="different search"):
        decode_cursor(cursor, SearchFilters(genres=("comedy",)), Sort.POPULARITY)
    with pytest.raises(InvalidCursor, match="different search"):
        decode_cursor(cursor, DRAMA, Sort.RATING)


def _forge(payload: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()


@pytest.mark.parametrize(
    "cursor",
    [
        "not base64 at all!!",
        _forge({"k": 1.0}),  # missing fields
        _forge({"k": 1.0, "i": "not-a-uuid", "h": "x"}),
        _forge(["a", "list"]),
    ],
)
def test_malformed_cursors_are_rejected(cursor: str) -> None:
    with pytest.raises(InvalidCursor):
        decode_cursor(cursor, DRAMA, Sort.POPULARITY)


def test_cursor_key_of_the_wrong_type_is_rejected() -> None:
    real = encode_cursor(Position(key=41.2, id=MOVIE), DRAMA, Sort.RELEASE_DATE)
    payload = json.loads(base64.urlsafe_b64decode(real + "=="))
    payload["k"] = 41.2  # a number where a date belongs

    with pytest.raises(InvalidCursor):
        decode_cursor(_forge(payload), DRAMA, Sort.RELEASE_DATE)
