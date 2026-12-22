"""Search & browse rules that need no database: sorting, cursors, turning text into a query.

Pagination is KEYSET ("continue after the last item I saw"), not OFFSET ("skip 40 rows"):
* OFFSET re-reads and throws away every skipped row (page 50 reads 1,000 rows), and if a
  movie is added while you scroll, an item slides from page 1 to page 2 and you see it twice.
* Keyset remembers the last item's sort value + id and asks for "the next ones after that".
  Every page costs the same, and inserts elsewhere can't cause repeats.
The cursor is that position, base64-encoded so clients treat it as an opaque token.
"""

import base64
import binascii
import hashlib
import json
import unicodedata
import uuid
from dataclasses import asdict, dataclass
from datetime import date
from enum import StrEnum

# A title must resemble the search text at least this much to count as a typo match
# (pg_trgm word_similarity, 0..1). Measured on the fixtures: "lantrn" vs "The Lantern
# Keeper" = 0.571 (should match); the closest wrong title = 0.429. Postgres' default is 0.6.
TYPO_THRESHOLD = 0.5
# Ratings from fewer votes than this are not ranked by `sort=rating` (they go last): a
# 9.5 from 3 votes shouldn't outrank a 7.9 from 5,000.
MIN_VOTES_FOR_RATING_SORT = 50

MAX_QUERY_WORDS = 8


def _words(text: str) -> list[str]:
    """Split into words of letters (L*), combining marks (M*) and digits (N*).

    Not regex `\\w`: it treats Indic vowel signs as non-letters, so Telugu "తెలుగు"
    (త + ె + ల + ు + గ + ు) would fall apart into "త", "ల", "గ". Postgres keeps it as one
    word, and so must we.
    """
    words: list[str] = []
    current: list[str] = []
    for char in text:
        if unicodedata.category(char)[0] in "LMN":
            current.append(char)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


class Sort(StrEnum):
    RELEVANCE = "relevance"  # only with q: best text match first
    POPULARITY = "popularity"  # most popular first (source-labelled popularity)
    RELEASE_DATE = "release_date"  # newest first
    RATING = "rating"  # best rated first (only movies with enough votes)


@dataclass(frozen=True)
class SearchFilters:
    q: str | None = None
    genres: tuple[str, ...] = ()  # any of these (OR); different filters combine with AND
    languages: tuple[str, ...] = ()  # original language
    countries: tuple[str, ...] = ()  # released in
    year_from: int | None = None
    year_to: int | None = None


SortKey = float | date | None


@dataclass(frozen=True)
class Position:
    """The last item of the previous page: its sort value (None sorts last) and id."""

    key: SortKey
    id: uuid.UUID


class InvalidCursor(ValueError):
    pass


def default_sort(filters: SearchFilters) -> Sort:
    return Sort.RELEVANCE if filters.q else Sort.POPULARITY


def prefix_tsquery(q: str) -> str | None:
    """'Lantern kee' -> 'lantern:* & kee:*' (every word, each as a prefix).

    Only letters/digits survive, so user text can never inject tsquery syntax like '|' or '!'.
    Returns None when nothing searchable is left (e.g. q = "?!").
    """
    words = [w.lower() for w in _words(q)][:MAX_QUERY_WORDS]
    return " & ".join(f"{word}:*" for word in words) or None


def _fingerprint(filters: SearchFilters, sort: Sort) -> str:
    """Ties a cursor to ONE query: page 2 of 'drama' can't be used to page 'comedy'."""
    canonical = json.dumps({"f": asdict(filters), "s": sort.value}, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def encode_cursor(position: Position, filters: SearchFilters, sort: Sort) -> str:
    key = position.key.isoformat() if isinstance(position.key, date) else position.key
    payload = {"k": key, "i": str(position.id), "h": _fingerprint(filters, sort)}
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


def decode_cursor(cursor: str, filters: SearchFilters, sort: Sort) -> Position:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        raw_key, movie_id, fingerprint = payload["k"], uuid.UUID(payload["i"]), payload["h"]
    except (ValueError, KeyError, TypeError, binascii.Error) as error:
        raise InvalidCursor("cursor is malformed") from error
    if fingerprint != _fingerprint(filters, sort):
        raise InvalidCursor("cursor belongs to a different search; start from the first page")

    key: SortKey
    if raw_key is None:
        key = None
    elif sort is Sort.RELEASE_DATE and isinstance(raw_key, str):
        try:
            key = date.fromisoformat(raw_key)
        except ValueError as error:
            raise InvalidCursor("cursor is malformed") from error
    elif sort is not Sort.RELEASE_DATE and isinstance(raw_key, int | float):
        key = float(raw_key)
    else:
        raise InvalidCursor("cursor is malformed")
    return Position(key=key, id=movie_id)
