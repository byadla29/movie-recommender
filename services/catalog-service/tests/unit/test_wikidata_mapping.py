"""Wikidata rows -> MovieRecord. Pure Python; the sample rows are made up but shaped exactly
like the query service's answers (verified against live responses on 2026-12-19)."""

from datetime import date

import pytest

from catalog_service.importing.records import MovieRecord
from catalog_service.importing.wikidata.mapping import (
    FilmRows,
    MappingReport,
    build_record,
    clean_label,
)
from catalog_service.vocabulary import load_vocabulary

UNIT = "http://www.wikidata.org/entity/"


def _film(*rows: tuple[str, str, str]) -> FilmRows:
    film = FilmRows(item="Q900001")
    for name, value, extra in rows:
        film.add(name, value, extra)
    return film


TELUGU_FILM = _film(
    ("label", "The Lantern Keeper", "en"),
    ("label", "దీపం కావలి", "te"),
    ("description", "2021 Telugu film", ""),
    ("language", "te", ""),
    ("language", "en", ""),
    ("language", "xx", ""),  # not in our vocabulary
    ("genre", "drama film", ""),
    ("genre", "romantic comedy", ""),
    ("genre", "epic film", ""),  # a style, not mapped
    ("country", "IN", ""),
    ("country", "DE", ""),  # not one of our countries
    ("date", "2021-03-12T00:00:00Z", "11|"),
    ("date", "2021-03-13T00:00:00Z", "11|US"),
    ("date", "2021-01-01T00:00:00Z", "9|IN"),  # year-only, released in India
    ("duration", "148", f"{UNIT}Q7727"),  # minutes
    ("imdb", "tt9000001", ""),
    ("sitelinks", "26", ""),
)


def _build(film: FilmRows, language: str = "te") -> tuple[MovieRecord | None, MappingReport]:
    report = MappingReport()
    record = build_record(film, original_language=language, vocab=load_vocabulary(), report=report)
    return record, report


def test_a_complete_film() -> None:
    record, report = _build(TELUGU_FILM)

    assert record is not None
    assert record.external_id == "Q900001"
    assert (record.title, record.original_title) == ("The Lantern Keeper", "దీపం కావలి")
    assert record.overview == "2021 Telugu film"
    assert (record.release_date, record.release_year) == (date(2021, 3, 12), 2021)
    assert record.runtime_minutes == 148
    assert record.genres == {"drama", "romance", "comedy"}
    assert record.spoken_languages == {"te", "en"}
    assert record.production_countries == {"IN"}
    assert record.releases == {"US": date(2021, 3, 13), "IN": None}
    assert record.metrics == {"sitelinks": 26.0}
    assert record.other_ids == {"imdb": "tt9000001"}
    assert report.unmapped_genres == {"epic film": 1}
    assert report.dropped_codes == {"language xx": 1, "country DE": 1}


def test_english_title_falls_back_to_the_shared_mul_label() -> None:
    record, _ = _build(_film(("label", "Quiet Orbit", "mul"), ("language", "en", "")), "en")

    assert record is not None
    assert record.title == "Quiet Orbit" and record.original_title is None


def test_original_language_label_is_the_last_resort_title() -> None:
    record, _ = _build(_film(("label", "దీపం కావలి", "te")))

    assert record is not None
    assert record.title == "దీపం కావలి" and record.original_title is None


def test_a_film_without_any_title_is_skipped_and_counted() -> None:
    record, report = _build(_film(("label", "Film", "de")))

    assert record is None and report.skipped == {"no usable title": 1}


def test_adult_films_are_skipped() -> None:
    record, report = _build(
        _film(("label", "x", "en"), ("genre", "drama film", ""), ("genre", "erotic film", ""))
    )

    assert record is None and report.skipped == {"adult genre": 1}


def test_a_year_only_date_gives_a_year_but_no_invented_day() -> None:
    record, _ = _build(_film(("label", "x", "en"), ("date", "2015-01-01T00:00:00Z", "9|")))

    assert record is not None
    assert (record.release_date, record.release_year) == (None, 2015)


def test_the_earliest_date_wins_and_odd_dates_are_ignored() -> None:
    record, _ = _build(
        _film(
            ("label", "x", "en"),
            ("date", "2016-05-01T00:00:00Z", "11|"),
            ("date", "2015-09-10T00:00:00Z", "11|"),  # festival premiere
            ("date", "-0044-03-15T00:00:00Z", "11|"),  # nonsense for a film: ignored
            ("date", "1500-01-01T00:00:00Z", "9|"),  # before cinema: ignored
        )
    )

    assert record is not None
    assert (record.release_date, record.release_year) == (date(2015, 9, 10), 2015)


@pytest.mark.parametrize(
    ("amount", "unit", "minutes"),
    [("148", "Q7727", 148), ("8880", "Q11574", 148), ("2.5", "Q25235", 150), ("3", "Q11573", None)],
)
def test_runtime_units(amount: str, unit: str, minutes: int | None) -> None:
    record, _ = _build(_film(("label", "x", "en"), ("duration", amount, f"{UNIT}{unit}")))

    assert record is not None and record.runtime_minutes == minutes


def test_the_discovery_language_always_counts_as_spoken() -> None:
    record, _ = _build(_film(("label", "x", "en")), "ta")

    assert record is not None and record.spoken_languages == {"ta"}


def test_film_without_sitelinks_or_imdb_has_no_metric_or_link() -> None:
    record, _ = _build(_film(("label", "x", "en"), ("imdb", "nm123", "")))  # nm = a person id

    assert record is not None
    assert record.metrics == {} and record.other_ids == {}


def test_genre_labels_are_matched_ignoring_case() -> None:
    record, report = _build(
        _film(("label", "x", "en"), ("genre", "Western film", ""), ("genre", "Film Noir", ""))
    )

    assert record is not None and record.genres == {"western", "crime"}
    assert not report.unmapped_genres


@pytest.mark.parametrize(
    ("label", "cleaned"),
    [
        ("शूल (1999 फ़िल्म)", "शूल"),  # Hindi: "(1999 film)"
        ("किंग (२०२६ चलचित्र)", "किंग"),  # Hindi, Devanagari digits
        ("దసరా (2022 సినిమా)", "దసరా"),  # Telugu
        ("జోష్ (సినిమా)", "జోష్"),
        ("Page 3 (2005 film)", "Page 3"),
        ("Ae Dil Hai Mushkil (Part 2)", "Ae Dil Hai Mushkil (Part 2)"),  # real bracket kept
        ("RRR", "RRR"),
        ("  Eega  ", "Eega"),
    ],
)
def test_disambiguation_notes_are_removed_from_labels(label: str, cleaned: str) -> None:
    assert clean_label(label) == cleaned


def test_a_cleaned_native_title_equal_to_the_title_is_not_repeated() -> None:
    record, _ = _build(_film(("label", "Josh", "en"), ("label", "Josh (film)", "te")))

    assert record is not None and record.title == "Josh" and record.original_title is None
