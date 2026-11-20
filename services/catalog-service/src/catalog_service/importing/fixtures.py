"""Our own fictional movies (no third-party data, so no licence questions).

Validation happens in two layers, both BEFORE anything touches the database:
1. Shape: Pydantic checks types, lengths, required fields and unknown keys.
2. Meaning: every language/genre/country code must be in our vocabulary, ids must be unique,
   and so on.
All problems are collected and reported together, so one run shows everything to fix.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from catalog_service.importing.records import MovieRecord
from catalog_service.vocabulary import Vocabulary, load_vocabulary

BUNDLED_FIXTURE = "movies.v1.json"
METRIC_NAME = re.compile(r"^[a-z][a-z_]{0,39}$")  # same rule as the source_metrics table

# A real, non-negative number: rejects NaN and Infinity (Python's json module accepts them).
MetricValue = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1, max_length=500)]


class _Strict(BaseModel):
    # Unknown keys are errors (a typo like "genre" must not be silently ignored).
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class FixtureRelease(_Strict):
    country: str
    release_date: date | None = None


class FixtureMovie(_Strict):
    id: str = Field(pattern=r"^fx-\d{3}$")
    title: Text
    original_title: Text | None = None
    overview: Annotated[str, Field(min_length=1, max_length=2000)] | None = None
    release_date: date | None = None
    runtime_minutes: Annotated[int, Field(ge=1, le=1000)] | None = None
    original_language: str
    spoken_languages: list[str] = Field(min_length=1)
    genres: list[str] = Field(min_length=1)
    production_countries: list[str] = Field(default_factory=list)
    releases: list[FixtureRelease] = Field(default_factory=list)
    metrics: dict[str, MetricValue] = Field(default_factory=dict)


class FixtureFile(_Strict):
    fixture_set: Literal["fictional-movies"]
    version: Literal[1]
    as_of: date  # the date the (made-up) metrics refer to
    license_note: Annotated[str, Field(min_length=10)]
    movies: list[FixtureMovie] = Field(min_length=1)


class FixtureError(Exception):
    """The fixture file is invalid. `problems` lists every issue found."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(f"{len(problems)} problem(s) in the fixture file")
        self.problems = problems


@dataclass(frozen=True)
class FixtureSet:
    license_note: str
    as_of: datetime
    records: list[MovieRecord]


def _duplicates(values: list[str]) -> set[str]:
    return {value for value, count in Counter(values).items() if count > 1}


def _unknown(values: list[str], allowed: frozenset[str] | set[str]) -> list[str]:
    return sorted(set(values) - set(allowed))


def find_problems(fixture: FixtureFile, vocab: Vocabulary) -> list[str]:
    """Meaning checks that a schema can't express. Pure: no I/O, easy to unit-test."""
    problems: list[str] = []
    for duplicate in sorted(_duplicates([m.id for m in fixture.movies])):
        problems.append(f"{duplicate}: id used more than once")

    for movie in fixture.movies:
        say = problems.append
        if movie.original_language not in vocab.languages:
            say(f"{movie.id}: unknown original_language '{movie.original_language}'")
        if movie.original_language not in movie.spoken_languages:
            say(f"{movie.id}: original_language must also be in spoken_languages")
        for code in _unknown(movie.spoken_languages, vocab.languages):
            say(f"{movie.id}: unknown spoken language '{code}'")
        for code in _unknown(movie.genres, set(vocab.genre_names)):
            say(f"{movie.id}: unknown genre '{code}'")
        release_countries = [r.country for r in movie.releases]
        for code in _unknown(movie.production_countries + release_countries, vocab.countries):
            say(f"{movie.id}: unknown country '{code}'")
        for name, values in (
            ("spoken_languages", movie.spoken_languages),
            ("genres", movie.genres),
            ("production_countries", movie.production_countries),
            ("releases", release_countries),
        ):
            for code in sorted(_duplicates(values)):
                say(f"{movie.id}: '{code}' listed twice in {name}")
        for metric in sorted(movie.metrics):
            if not METRIC_NAME.match(metric):
                say(f"{movie.id}: bad metric name '{metric}' (lowercase letters and _)")
    return problems


def _record(movie: FixtureMovie) -> MovieRecord:
    return MovieRecord(
        external_id=movie.id,
        title=movie.title,
        original_title=movie.original_title,
        overview=movie.overview,
        release_date=movie.release_date,
        runtime_minutes=movie.runtime_minutes,
        original_language=movie.original_language,
        poster_path=None,  # fictional movies have no posters
        genres=frozenset(movie.genres),
        spoken_languages=frozenset(movie.spoken_languages),
        production_countries=frozenset(movie.production_countries),
        releases={r.country: r.release_date for r in movie.releases},
        metrics=dict(movie.metrics),
    )


def parse_fixture(text: str, vocab: Vocabulary | None = None) -> FixtureSet:
    """Validate the whole file; raise FixtureError listing every problem, or return records."""
    try:
        fixture = FixtureFile.model_validate_json(text)
    except ValidationError as error:
        raise FixtureError(
            [
                f"{'.'.join(str(part) for part in e['loc']) or '(file)'}: {e['msg']}"
                for e in error.errors()
            ]
        ) from None
    problems = find_problems(fixture, vocab or load_vocabulary())
    if problems:
        raise FixtureError(problems)
    return FixtureSet(
        license_note=fixture.license_note,
        as_of=datetime(fixture.as_of.year, fixture.as_of.month, fixture.as_of.day, tzinfo=UTC),
        records=[_record(movie) for movie in fixture.movies],
    )


def load_fixture(path: Path | None = None) -> FixtureSet:
    """Read a fixture file (default: the bundled fictional movies) and validate it."""
    if path is None:
        text = files("catalog_service").joinpath("fixtures", BUNDLED_FIXTURE).read_text("utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    return parse_fixture(text)
