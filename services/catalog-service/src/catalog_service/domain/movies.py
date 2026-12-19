"""A movie as the read API sees it, and the rules for presenting its numbers honestly.

Every number we show says WHO it comes from and WHEN (see docs/dataset-strategy.md): the
UI must be able to say "TMDB popularity, as of 20 Nov" or "fictional demo data", never just
"popular".
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

# When a movie has numbers from several sources, show the most trustworthy one.
# MovieLens is left out on purpose: its ratings use another scale (0.5-5) and its counts
# measure a different population; Phase 4 decides how (and whether) to show them.
# "tmdb" is not imported (its terms forbid use with ML apps, docs/adr/0002) but stays
# understood here in case written permission is ever granted.
SOURCE_PREFERENCE = ("tmdb", "wikidata", "fixture")

# Each source's popularity is a DIFFERENT kind of number, so it is always shown with its
# name: "sitelinks" = how many Wikipedia language editions have an article on the film.
# Numbers of different kinds must not be compared with each other as if they were one scale.
POPULARITY_METRIC = {"tmdb": "popularity", "wikidata": "sitelinks", "fixture": "popularity"}

POSTER_SIZE_CARD = "w342"  # small cards in lists and rows
POSTER_SIZE_DETAILS = "w500"  # the details page


@dataclass(frozen=True)
class MetricValue:
    value: float
    as_of: datetime


@dataclass(frozen=True)
class MovieData:
    id: uuid.UUID
    title: str
    original_title: str | None
    overview: str | None
    release_date: date | None
    release_year: int | None
    runtime_minutes: int | None
    original_language: str | None
    poster_path: str | None
    updated_at: datetime
    genres: tuple[str, ...] = ()
    spoken_languages: tuple[str, ...] = ()
    production_countries: tuple[str, ...] = ()
    releases: tuple[tuple[str, date | None], ...] = ()  # (country, date) sorted by country
    external_ids: dict[str, str] = field(default_factory=dict)  # source -> id there
    metrics: dict[tuple[str, str], MetricValue] = field(default_factory=dict)  # (source, name)


@dataclass(frozen=True)
class Popularity:
    value: float
    metric: str  # what kind of number: "popularity" (TMDB/fixture) or "sitelinks" (Wikidata)
    source: str
    as_of: datetime


@dataclass(frozen=True)
class Rating:
    mean: float
    count: int
    source: str
    as_of: datetime


def pick_popularity(movie: MovieData) -> Popularity | None:
    for source in SOURCE_PREFERENCE:
        name = POPULARITY_METRIC[source]
        metric = movie.metrics.get((source, name))
        if metric is not None:
            return Popularity(value=metric.value, metric=name, source=source, as_of=metric.as_of)
    return None


def pick_rating(movie: MovieData) -> Rating | None:
    """Mean and count must come from the SAME source (never TMDB's mean with another count).

    A mean from zero votes means nothing, so it is not shown at all.
    """
    for source in SOURCE_PREFERENCE:
        mean = movie.metrics.get((source, "vote_average"))
        count = movie.metrics.get((source, "vote_count"))
        if mean is not None and count is not None and count.value >= 1:
            return Rating(mean=mean.value, count=int(count.value), source=source, as_of=mean.as_of)
    return None


def poster_url(base_url: str, size: str, poster_path: str | None) -> str | None:
    """e.g. ("https://image.tmdb.org/t/p", "w342", "/abc.jpg") -> ".../t/p/w342/abc.jpg"."""
    if not poster_path:
        return None
    return f"{base_url.rstrip('/')}/{size}{poster_path}"
