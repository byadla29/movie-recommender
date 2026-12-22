"""Watchlist rules that need neither HTTP nor SQL: the size limit, paging cursors, id lists.

Paging by position ("keyset pagination"): the list is ordered newest first by
(added_at, movie_id). A page ends at some item; the cursor is that item's position, and the
next page is "everything after this position". Unlike "skip the first 40 rows", this does not
repeat or skip items when something is added or removed between two page loads.
movie_id breaks ties: two movies saved in the same microsecond still have a fixed order.
"""

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from user_service.domain.errors import DomainValidationError, FieldError

MAX_WATCHLIST_ITEMS = 1000  # per user; keeps one account from growing without limit
MAX_CONTAINS_IDS = 100


@dataclass(frozen=True)
class Position:
    added_at: datetime
    movie_id: uuid.UUID


def encode_cursor(position: Position) -> str:
    payload = {"a": position.added_at.isoformat(), "m": str(position.movie_id)}
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> Position:
    """Turn a cursor back into a position; anything malformed is a 422, never a 500."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        added_at = datetime.fromisoformat(payload["a"])
        movie_id = uuid.UUID(payload["m"])
    except (binascii.Error, ValueError, TypeError, KeyError, AttributeError):
        raise _invalid("cursor", "Invalid cursor", "invalid_cursor") from None
    if added_at.tzinfo is None:  # we only ever write timezone-aware times
        raise _invalid("cursor", "Invalid cursor", "invalid_cursor")
    return Position(added_at, movie_id)


def parse_movie_ids(raw: str) -> list[uuid.UUID]:
    """Comma-separated ids -> up to 100 distinct UUIDs, in the order given."""
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if not parts:
        raise _invalid("movie_ids", "Give at least one movie id", "too_short")
    try:
        ids = list(dict.fromkeys(uuid.UUID(part) for part in parts))  # keeps first occurrence
    except ValueError:
        raise _invalid("movie_ids", "Every movie id must be a UUID", "uuid_parsing") from None
    if len(ids) > MAX_CONTAINS_IDS:
        raise _invalid("movie_ids", f"At most {MAX_CONTAINS_IDS} movie ids", "too_long")
    return ids


def _invalid(field: str, msg: str, type_: str) -> DomainValidationError:
    return DomainValidationError([FieldError(loc=("query", field), msg=msg, type=type_)])
