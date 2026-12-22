"""One movie as an importer hands it to the writer, whatever the source.

Every source (our fixtures now, TMDB in step 3.5) is first turned into `MovieRecord`s that
are already validated. The writer then never needs to know which source it is dealing with.
"""

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class MovieRecord:
    external_id: str  # the movie's id AT THE SOURCE, e.g. "fx-001" or TMDB "12345"
    title: str
    original_language: str
    original_title: str | None = None
    overview: str | None = None
    release_date: date | None = None  # only when known to the exact day
    release_year: int | None = None  # when only the year is known (derived from the date if set)
    runtime_minutes: int | None = None
    poster_path: str | None = None
    genres: frozenset[str] = frozenset()
    spoken_languages: frozenset[str] = frozenset()
    production_countries: frozenset[str] = frozenset()
    # country -> release date there (None = released, date unknown)
    releases: dict[str, date | None] = field(default_factory=dict)
    # metric name -> value, e.g. {"popularity": 41.2}; stored per source with an as-of time
    metrics: dict[str, float] = field(default_factory=dict)
    # the same film's id in other catalogues, e.g. {"imdb": "tt2631186"} (links MovieLens later)
    other_ids: dict[str, str] = field(default_factory=dict)
