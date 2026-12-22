"""Which number we show, from which source; poster URLs."""

import uuid
from datetime import UTC, datetime

from catalog_service.domain.movies import (
    MetricValue,
    MovieData,
    pick_popularity,
    pick_rating,
    poster_url,
)

NOV = datetime(2026, 11, 20, tzinfo=UTC)
OCT = datetime(2026, 10, 1, tzinfo=UTC)


def _movie(metrics: dict[tuple[str, str], MetricValue]) -> MovieData:
    return MovieData(
        id=uuid.uuid4(),
        title="x",
        original_title=None,
        overview=None,
        release_date=None,
        release_year=None,
        runtime_minutes=None,
        original_language="te",
        poster_path=None,
        updated_at=NOV,
        metrics=metrics,
    )


def test_popularity_prefers_tmdb_over_fixture() -> None:
    movie = _movie(
        {
            ("fixture", "popularity"): MetricValue(10.0, OCT),
            ("tmdb", "popularity"): MetricValue(54.3, NOV),
        }
    )

    popularity = pick_popularity(movie)

    assert popularity is not None
    assert (popularity.value, popularity.source, popularity.as_of) == (54.3, "tmdb", NOV)


def test_popularity_falls_back_to_the_only_source_there_is() -> None:
    popularity = pick_popularity(_movie({("fixture", "popularity"): MetricValue(41.2, NOV)}))

    assert popularity is not None and popularity.source == "fixture"


def test_no_popularity_and_movielens_is_never_shown() -> None:
    assert pick_popularity(_movie({})) is None
    assert pick_popularity(_movie({("movielens", "popularity"): MetricValue(3.0, NOV)})) is None


def test_rating_takes_mean_and_count_from_the_same_source() -> None:
    # TMDB has only a count; the fixture has both. Mixing TMDB's count with the fixture's
    # mean would invent a number nobody measured, so the fixture pair is used.
    movie = _movie(
        {
            ("tmdb", "vote_count"): MetricValue(900, NOV),
            ("fixture", "vote_average"): MetricValue(7.8, OCT),
            ("fixture", "vote_count"): MetricValue(1840, OCT),
        }
    )

    rating = pick_rating(movie)

    assert rating is not None
    assert (rating.mean, rating.count, rating.source, rating.as_of) == (7.8, 1840, "fixture", OCT)


def test_a_mean_from_zero_votes_is_not_a_rating() -> None:
    movie = _movie(
        {
            ("tmdb", "vote_average"): MetricValue(0.0, NOV),
            ("tmdb", "vote_count"): MetricValue(0, NOV),
        }
    )

    assert pick_rating(movie) is None


def test_poster_url_is_built_from_our_base_and_a_relative_path() -> None:
    url = poster_url("https://image.tmdb.org/t/p/", "w342", "/abc123.jpg")

    assert url == "https://image.tmdb.org/t/p/w342/abc123.jpg"
    assert poster_url("https://image.tmdb.org/t/p", "w342", None) is None


def test_wikidata_popularity_is_labelled_as_sitelinks() -> None:
    popularity = pick_popularity(_movie({("wikidata", "sitelinks"): MetricValue(48, NOV)}))

    assert popularity is not None
    assert (popularity.value, popularity.metric, popularity.source) == (48, "sitelinks", "wikidata")


def test_a_wikidata_metric_with_the_wrong_name_is_not_popularity() -> None:
    # Wikidata's popularity number is "sitelinks"; a stray "popularity" row from it is ignored.
    assert pick_popularity(_movie({("wikidata", "popularity"): MetricValue(5, NOV)})) is None


def test_wikidata_is_preferred_over_fictional_fixture_numbers() -> None:
    movie = _movie(
        {
            ("fixture", "popularity"): MetricValue(41.2, NOV),
            ("wikidata", "sitelinks"): MetricValue(12, NOV),
        }
    )

    popularity = pick_popularity(movie)

    assert popularity is not None and popularity.source == "wikidata"
