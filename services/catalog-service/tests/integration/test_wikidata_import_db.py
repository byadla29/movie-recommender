"""Writing Wikidata films (from the mapping) into the real Compose Postgres, rolled back.

No network: records come from made-up rows shaped like Wikidata's answers.

Run:  RUN_INTEGRATION=1 uv run pytest tests/integration
"""

import os
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from catalog_service.importing.records import MovieRecord
from catalog_service.importing.runner import ImportSummary, import_movies
from catalog_service.importing.wikidata.mapping import FilmRows, MappingReport, build_record
from catalog_service.models import ExternalId, ImportRun, Movie, SourceMetric
from catalog_service.vocabulary import load_vocabulary

pytestmark = [
    pytest.mark.skipif(os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1"),
    pytest.mark.usefixtures("db_session_override"),
]
AS_OF = datetime(2026, 12, 20, tzinfo=UTC)
LATER = datetime(2026, 12, 27, tzinfo=UTC)


def _record(item: str, title: str, imdb: str, year_only: bool = False) -> MovieRecord:
    film = FilmRows(item=item)
    for name, value, extra in [
        ("label", title, "en"),
        ("label", f"{title} (తెలుగు)", "te"),
        ("genre", "action film", ""),
        ("date", "2015-07-10T00:00:00Z", "9|" if year_only else "11|"),
        ("imdb", imdb, ""),
        ("sitelinks", "48", ""),
    ]:
        film.add(name, value, extra)
    record = build_record(
        film, original_language="te", vocab=load_vocabulary(), report=MappingReport()
    )
    assert record is not None
    return record


@pytest.fixture
def empty(session: Session) -> Session:
    session.execute(delete(Movie))
    session.execute(delete(ImportRun))
    return session


def _import(session: Session, records: list[MovieRecord], as_of: datetime = AS_OF) -> ImportSummary:
    return import_movies(
        session,
        source="wikidata",
        license_note="Wikidata, CC0 1.0 (test)",
        as_of=as_of,
        records=records,
        genre_names=load_vocabulary().genre_names,
    )


def test_wikidata_films_import_once_and_link_imdb(empty: Session) -> None:
    records = [
        _record("Q900001", "Film One", "tt900001"),
        _record("Q900002", "Film Two", "tt900002", year_only=True),
    ]

    first = _import(empty, records)
    second = _import(empty, records)

    assert (first.inserted, second.inserted, second.skipped) == (2, 0, 2)
    rows = empty.execute(select(ExternalId.source, ExternalId.external_id))
    ids = {(source, external_id) for source, external_id in rows}
    assert ids == {
        ("wikidata", "Q900001"),
        ("imdb", "tt900001"),
        ("wikidata", "Q900002"),
        ("imdb", "tt900002"),
    }
    year_only = empty.scalars(select(Movie).where(Movie.title == "Film Two")).one()
    assert (year_only.release_date, year_only.release_year) == (None, 2015)


def _sitelinks_metric(session: Session) -> tuple[float, datetime]:
    row = session.execute(
        select(SourceMetric.value, SourceMetric.as_of).where(SourceMetric.source == "wikidata")
    ).one()
    return row.value, row.as_of


def test_a_later_run_with_the_same_data_changes_nothing(empty: Session) -> None:
    # Regression: each live run is stamped "now"; the new date alone must not count as a change.
    record = _record("Q900001", "Film One", "tt900001")
    _import(empty, [record])

    summary = _import(empty, [record], as_of=LATER)

    assert (summary.updated, summary.skipped) == (0, 1)
    assert _sitelinks_metric(empty) == (48, AS_OF)


def test_an_unchanged_metric_keeps_its_date_when_other_fields_change(empty: Session) -> None:
    record = _record("Q900001", "Film One", "tt900001")
    _import(empty, [record])

    retitled = _import(empty, [replace(record, title="Film One!")], as_of=LATER)
    assert retitled.updated == 1 and _sitelinks_metric(empty) == (48, AS_OF)

    grown = _import(empty, [replace(record, metrics={"sitelinks": 50.0})], as_of=LATER)
    assert grown.updated == 1 and _sitelinks_metric(empty) == (50, LATER)


def test_a_corrected_imdb_id_replaces_the_old_link(empty: Session) -> None:
    record = _record("Q900001", "Film One", "tt900001")
    _import(empty, [record])

    summary = _import(empty, [replace(record, other_ids={"imdb": "tt900009"})])

    assert summary.updated == 1
    links = set(empty.scalars(select(ExternalId.external_id).where(ExternalId.source == "imdb")))
    assert links == {"tt900009"}


def test_api_labels_wikidata_popularity_as_sitelinks(empty: Session, client: TestClient) -> None:
    _import(empty, [_record("Q900001", "Film One", "tt900001")])

    item = client.get("/v1/movies?q=film%20one").json()["items"][0]

    assert item["title"] == "Film One" and item["original_title"] == "Film One (తెలుగు)"
    assert item["popularity"]["metric"] == "sitelinks"
    assert item["popularity"]["source"] == "wikidata" and item["popularity"]["value"] == 48
    assert item["rating"] is None  # Wikidata has no ratings
