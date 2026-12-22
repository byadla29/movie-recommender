"""Fetch films from Wikidata: find the top films per language, then their details in batches.

Everything is fetched and checked in memory first; the database is written afterwards in
one short all-or-nothing transaction (runner.import_movies). A network failure half-way
through therefore leaves the catalog untouched.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Protocol

from catalog_service.importing.records import MovieRecord
from catalog_service.importing.wikidata import queries
from catalog_service.importing.wikidata.mapping import FilmRows, MappingReport, build_record
from catalog_service.vocabulary import Vocabulary

Progress = Callable[[str], None]


class Querier(Protocol):
    """Anything that runs a SPARQL query: the real SparqlClient, or a fake in tests."""

    def query(self, sparql: str) -> list[dict[str, str]]: ...


@dataclass
class FetchResult:
    records: list[MovieRecord]
    report: MappingReport
    found_per_language: dict[str, int] = field(default_factory=dict)
    duplicates_across_languages: int = 0
    duplicate_imdb_ids_dropped: int = 0


def fetch_films(
    client: Querier,
    *,
    languages: list[str],
    max_per_language: int,
    vocab: Vocabulary,
    batch_size: int = queries.MAX_BATCH,
    progress: Progress = lambda _: None,
) -> FetchResult:
    # 1. Discovery: the most-covered films per language. A film found by an earlier language
    #    (e.g. a Telugu-Tamil bilingual found via Telugu) keeps that language as original.
    original_language: dict[str, str] = {}
    found: dict[str, int] = {}
    duplicates = 0
    for language in languages:
        rows = client.query(queries.top_films(language, max_per_language))
        found[language] = len(rows)
        for row in rows:
            item = queries.item_id(row["film"])
            if item in original_language:
                duplicates += 1
            else:
                original_language[item] = language
        progress(f"found {len(rows)} {language} films")

    # 2. Details in batches.
    items = list(original_language)
    films = {item: FilmRows(item=item) for item in items}
    batches = [items[i : i + batch_size] for i in range(0, len(items), batch_size)]
    for number, batch in enumerate(batches, start=1):
        for row in client.query(queries.film_details(batch, languages)):
            films[queries.item_id(row["film"])].add(
                row["field"], row["value"], row.get("extra", "")
            )
        progress(f"details: batch {number}/{len(batches)}")

    # 3. Map, keeping each IMDb id on one film only (Wikidata occasionally has duplicates;
    #    the database would reject the second one and fail the whole import).
    report = MappingReport()
    records: list[MovieRecord] = []
    imdb_seen: set[str] = set()
    imdb_dropped = 0
    for item in items:
        record = build_record(
            films[item], original_language=original_language[item], vocab=vocab, report=report
        )
        if record is None:
            continue
        imdb = record.other_ids.get("imdb")
        if imdb is not None:
            if imdb in imdb_seen:
                imdb_dropped += 1
                record = replace(record, other_ids={})
            imdb_seen.add(imdb)
        records.append(record)

    return FetchResult(
        records=records,
        report=report,
        found_per_language=found,
        duplicates_across_languages=duplicates,
        duplicate_imdb_ids_dropped=imdb_dropped,
    )
