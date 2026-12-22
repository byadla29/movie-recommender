"""The allowed codes, loaded from the vocabulary contract files.

The JSON files in `catalog_service/vocab/` are copies of `contracts/vocab/` made by
`scripts/sync-vocab.sh` (CI fails if they drift). Never edit the copies by hand.
"""

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Any


@dataclass(frozen=True)
class Vocabulary:
    languages: frozenset[str]
    # code -> (English name, name in that language), e.g. "te" -> ("Telugu", "తెలుగు")
    language_names: dict[str, tuple[str, str]]
    genre_names: dict[str, str]  # slug -> display name, e.g. "science-fiction" -> "Science Fiction"
    countries: frozenset[str]


def _items(file_name: str) -> list[dict[str, Any]]:
    text = files("catalog_service").joinpath("vocab", file_name).read_text(encoding="utf-8")
    items: list[dict[str, Any]] = json.loads(text)["items"]
    return items


@lru_cache
def load_vocabulary() -> Vocabulary:
    """Read the files once per process; they only change with a new release."""
    languages = _items("languages.v1.json")
    return Vocabulary(
        languages=frozenset(item["code"] for item in languages),
        language_names={item["code"]: (item["name"], item["native_name"]) for item in languages},
        genre_names={item["code"]: item["name"] for item in _items("genres.v1.json")},
        countries=frozenset(item["code"] for item in _items("regions.v1.json")),
    )
