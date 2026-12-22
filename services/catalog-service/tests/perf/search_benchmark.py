"""Measure GET /v1/movies latency (p50/p95) on a catalog of N synthetic movies.

    uv run python tests/perf/search_benchmark.py --movies 5000
    uv run python tests/perf/search_benchmark.py --real   # the imported films only, real queries

Safe for your data: everything happens inside ONE transaction that is always rolled back.
The synthetic movies are never visible to anyone else and disappear afterwards.

What is measured: the full request inside the service (routing, validation, SQL, building
JSON) via an in-process client, against the real Compose Postgres. Not included: network
between machines and the BFF. Numbers are from one dev laptop, not a capacity claim.
"""

import argparse
import random
import statistics
import time
import urllib.parse
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from catalog_service.db import get_engine, get_session
from catalog_service.main import create_app
from catalog_service.models import (
    Genre,
    Movie,
    MovieCountry,
    MovieGenre,
    MovieSpokenLanguage,
    SourceMetric,
)
from catalog_service.vocabulary import load_vocabulary

ADJECTIVES = [
    "silent",
    "golden",
    "broken",
    "hidden",
    "last",
    "red",
    "iron",
    "paper",
    "burning",
    "frozen",
    "distant",
    "secret",
    "wild",
    "quiet",
    "hollow",
    "crimson",
    "lonely",
    "electric",
    "ancient",
    "bitter",
    "velvet",
    "twisted",
    "lost",
    "midnight",
]
NOUNS = [
    "river",
    "lantern",
    "ferry",
    "monsoon",
    "kingdom",
    "garden",
    "mirror",
    "signal",
    "harbor",
    "temple",
    "storm",
    "orchard",
    "compass",
    "festival",
    "railway",
    "desert",
    "forest",
    "island",
    "letter",
    "promise",
    "shadow",
]
PLACES = [
    "madras",
    "hyderabad",
    "lucknow",
    "kochi",
    "mysore",
    "delhi",
    "goa",
    "shimla",
    "pune",
    "agra",
]
LANGUAGES = ["te"] * 3 + ["hi"] * 3 + ["ta"] * 2 + ["en"] * 3 + ["ml", "kn", "bn"]
COUNTRIES = ["IN", "US", "GB", "AE", "SG", "CA", "AU"]
AS_OF = datetime(2026, 11, 20, tzinfo=UTC)

SCENARIOS: list[tuple[str, str]] = [
    ("browse: most popular", "/v1/movies"),
    ("browse: language te", "/v1/movies?language=te"),
    ("browse: genre + language", "/v1/movies?genre=drama&genre=romance&language=hi"),
    ("browse: country + years, newest", "/v1/movies?country=IN&year_from=2015&sort=release_date"),
    ("browse: best rated", "/v1/movies?sort=rating"),
    ("search: one word", "/v1/movies?q=lantern"),
    ("search: two words", "/v1/movies?q=golden%20river"),
    ("search: prefix as typed", "/v1/movies?q=monso"),
    ("search: typo", "/v1/movies?q=lanturn"),
    ("search: no match", "/v1/movies?q=zzqx"),
    ("search + filter", "/v1/movies?q=river&language=te&sort=popularity"),
]

# Real searches for the imported Wikidata catalog (--real): what users of this app type.
REAL_SCENARIOS: list[tuple[str, str]] = [
    ("browse: most popular", "/v1/movies"),
    ("browse: language te", "/v1/movies?language=te&sort=popularity"),
    ("browse: te + thriller + 2015+", "/v1/movies?language=te&genre=thriller&year_from=2015"),
    ("browse: hi, newest first", "/v1/movies?language=hi&sort=release_date"),
    ("search: baahubali", "/v1/movies?q=baahubali"),
    ("search: typo bahubali", "/v1/movies?q=bahubali"),
    ("search: Telugu script", "/v1/movies?q=" + urllib.parse.quote("బాహుబలి")),
    ("search: Hindi script", "/v1/movies?q=" + urllib.parse.quote("दिलवाले")),
    ("search: prefix as typed", "/v1/movies?q=pus"),
    ("search: two words", "/v1/movies?q=the%20godfather"),
    ("search: no match", "/v1/movies?q=zzqx"),
    ("search + filter", "/v1/movies?q=love&language=ta&sort=popularity"),
]


def _title(rng: random.Random) -> str:
    shape = rng.randrange(3)
    if shape == 0:
        return f"The {rng.choice(ADJECTIVES).title()} {rng.choice(NOUNS).title()}"
    if shape == 1:
        return f"{rng.choice(NOUNS).title()} of {rng.choice(PLACES).title()}"
    return f"{rng.choice(ADJECTIVES).title()} {rng.choice(NOUNS).title()} {rng.randrange(1, 4)}"


def add_synthetic_movies(connection: Connection, count: int, seed: int = 42) -> None:
    # Fixed seed: the same fake catalog every run, so numbers are comparable (not for secrets).
    rng = random.Random(seed)  # noqa: S311
    genres = list(load_vocabulary().genre_names.items())
    connection.execute(
        insert(Genre).values([{"slug": s, "name": n} for s, n in genres]).on_conflict_do_nothing()
    )
    movies, links, spoken, countries, metrics = [], [], [], [], []
    for _ in range(count):
        movie_id = uuid.uuid4()
        language = rng.choice(LANGUAGES)
        released = date(1990, 1, 1) + timedelta(days=rng.randrange(36 * 365))
        movies.append(
            {
                "id": movie_id,
                "title": _title(rng),
                "original_language": language,
                "release_date": released,
                "runtime_minutes": rng.randrange(80, 190),
            }
        )
        for slug, _name in rng.sample(genres, rng.randrange(1, 4)):
            links.append({"movie_id": movie_id, "genre_slug": slug})
        spoken.append({"movie_id": movie_id, "language_code": language})
        for code in rng.sample(COUNTRIES, rng.randrange(1, 4)):
            countries.append(
                {
                    "movie_id": movie_id,
                    "country_code": code,
                    "kind": "release",
                    "release_date": released,
                }
            )
        popularity = round(rng.paretovariate(1.5), 3)  # few very popular, many niche
        votes = int(rng.paretovariate(1.2) * 20)
        for metric, value in (
            ("popularity", popularity),
            ("vote_average", round(rng.uniform(4.0, 8.8), 1)),
            ("vote_count", votes),
        ):
            metrics.append(
                {
                    "movie_id": movie_id,
                    "source": "fixture",
                    "metric": metric,
                    "value": value,
                    "as_of": AS_OF,
                }
            )
    for model, rows in (
        (Movie, movies),
        (MovieGenre, links),
        (MovieSpokenLanguage, spoken),
        (MovieCountry, countries),
        (SourceMetric, metrics),
    ):
        connection.execute(insert(model), rows)
    # Fresh table statistics, so Postgres plans queries for 5k rows, not for the 30 it saw.
    connection.execute(text("ANALYZE movies, movie_genres, movie_countries, source_metrics"))


def _percentile(samples: list[float], fraction: float) -> float:
    ordered = sorted(samples)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))]


def measure(client: TestClient, url: str, runs: int) -> dict[str, Any]:
    for _ in range(3):  # warm-up: first calls pay one-off costs (connections, caches)
        client.get(url)
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        response = client.get(url)
        samples.append((time.perf_counter() - start) * 1000)
        assert response.status_code == 200, response.text
    return {
        "results": len(response.json()["items"]),
        "p50": statistics.median(samples),
        "p95": _percentile(samples, 0.95),
        "max": max(samples),
        "samples": samples,
    }


def page_url(client: TestClient, page: int) -> str:
    """URL of page `page` of 'most popular' (follows next_cursor page-1 times)."""
    url = "/v1/movies"
    for _ in range(page - 1):
        url = f"/v1/movies?cursor={client.get(url).json()['next_cursor']}"
    return url


def explain(connection: Connection, query: str) -> list[str]:
    return [row[0] for row in connection.execute(text(f"EXPLAIN ANALYZE {query}"))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--movies", type=int, default=5000)
    parser.add_argument("--runs", type=int, default=50, help="requests per scenario")
    parser.add_argument(
        "--real", action="store_true", help="no synthetic movies; real queries on imported films"
    )
    args = parser.parse_args()
    synthetic = 0 if args.real else args.movies
    scenarios = REAL_SCENARIOS if args.real else SCENARIOS

    app = create_app()
    with get_engine().connect() as connection:
        transaction = connection.begin()
        try:
            start = time.perf_counter()
            if synthetic:
                add_synthetic_movies(connection, synthetic)
            total = connection.scalar(text("SELECT count(*) FROM movies WHERE NOT adult"))
            print(
                f"catalog: {total} movies ({synthetic} synthetic, added in "
                f"{time.perf_counter() - start:.1f} s, will be rolled back)\n"
            )

            def session_on_this_connection() -> Iterator[Session]:
                with Session(bind=connection, join_transaction_mode="create_savepoint") as s:
                    yield s

            app.dependency_overrides[get_session] = session_on_this_connection
            everything: list[float] = []
            print(f"{'scenario':34} {'results':>7} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8}")
            with TestClient(app) as client:
                for name, url in scenarios:
                    result = measure(client, url, args.runs)
                    everything += result["samples"]
                    print(
                        f"{name:34} {result['results']:>7} {result['p50']:>8.1f} "
                        f"{result['p95']:>8.1f} {result['max']:>8.1f}"
                    )
                print(
                    f"\nALL {len(everything)} requests: p50 {statistics.median(everything):.1f} ms,"
                    f" p95 {_percentile(everything, 0.95):.1f} ms"
                )
                print("\n'most popular', deeper pages (keyset: no rows skipped and re-read):")
                for page in (1, 10, 50):
                    result = measure(client, page_url(client, page), 20)
                    print(
                        f"    page {page:>2}: p50 {result['p50']:.1f} ms, "
                        f"p95 {result['p95']:.1f} ms"
                    )

            connection.execute(
                text("SELECT set_config('pg_trgm.word_similarity_threshold', '0.5', true)")
            )
            typo = (
                "SELECT id FROM movies WHERE search_tsv @@ to_tsquery('simple', 'lanturn:*') "
                "OR 'lanturn' <% title"
            )
            print("\nquery plan, typo search, as Postgres chooses it:")
            for line in explain(connection, typo):
                print("   ", line)
            # Forbid reading the whole table, to see what the index route would cost.
            connection.execute(text("SELECT set_config('enable_seqscan', 'off', true)"))
            print("\nsame query, forced to use the indexes:")
            for line in explain(connection, typo):
                print("   ", line)
        finally:
            transaction.rollback()
    print("\nrolled back: your catalog is unchanged.")


if __name__ == "__main__":
    main()
