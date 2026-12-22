"""Query building (no injection) and the fetch pipeline with a fake Wikidata."""

import pytest

from catalog_service.importing.wikidata import queries
from catalog_service.importing.wikidata.fetch import fetch_films
from catalog_service.vocabulary import load_vocabulary

E = "http://www.wikidata.org/entity/"


@pytest.mark.parametrize("bad", ['te" } DROP', "TE", "telugu", ""])
def test_bad_language_codes_never_reach_a_query(bad: str) -> None:
    with pytest.raises(ValueError, match="language code"):
        queries.top_films(bad, 10)


@pytest.mark.parametrize("bad", ["Q1 }", "P31", "Q0", "q5", "Q1; DELETE"])
def test_bad_item_ids_never_reach_a_query(bad: str) -> None:
    with pytest.raises(ValueError, match="item id"):
        queries.film_details(["Q42", bad], ["te"])


def test_details_query_contains_the_items_and_label_languages() -> None:
    sparql = queries.film_details(["Q42", "Q7"], ["te", "hi"])

    assert "VALUES ?film { wd:Q42 wd:Q7 }" in sparql
    assert 'IN ("en", "hi", "mul", "te")' in sparql


def test_batch_size_and_limit_are_bounded() -> None:
    with pytest.raises(ValueError):
        queries.film_details([f"Q{i}" for i in range(1, 52)], ["te"])
    with pytest.raises(ValueError):
        queries.top_films("te", 0)


class FakeWikidata:
    """Answers discovery and details queries from canned rows; records what was asked."""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.top = {"te": ["Q1", "Q2", "Q3"], "ta": ["Q3", "Q4"]}  # Q3: Telugu-Tamil bilingual
        self.details = {
            "Q1": [("label", "Film One", "en"), ("imdb", "tt100", "")],
            "Q2": [("label", "Film Two", "en"), ("imdb", "tt100", "")],  # same IMDb id
            "Q3": [("label", "Bilingual", "en")],
            "Q4": [("label", "Film Four", "en"), ("genre", "pornographic film", "")],
        }

    def query(self, sparql: str) -> list[dict[str, str]]:
        self.queries.append(sparql)
        for language, items in self.top.items():
            if f'wdt:P218 "{language}"' in sparql:
                return [{"film": E + item, "sitelinks": "5"} for item in items]
        return [
            {"film": E + item, "field": name, "value": value, "extra": extra}
            for item, rows in self.details.items()
            if f"wd:{item} " in sparql or f"wd:{item} }}" in sparql
            for name, value, extra in rows
        ]


def test_fetch_combines_languages_batches_and_reports_what_was_dropped() -> None:
    fake = FakeWikidata()
    progress: list[str] = []

    result = fetch_films(
        fake,
        languages=["te", "ta"],
        max_per_language=10,
        vocab=load_vocabulary(),
        batch_size=2,
        progress=progress.append,
    )

    assert result.found_per_language == {"te": 3, "ta": 2}
    assert result.duplicates_across_languages == 1  # Q3 found twice, kept once
    by_id = {record.external_id: record for record in result.records}
    assert set(by_id) == {"Q1", "Q2", "Q3"}  # Q4 skipped (adult)
    assert by_id["Q3"].original_language == "te"  # first language that found it
    assert by_id["Q1"].other_ids == {"imdb": "tt100"}
    assert by_id["Q2"].other_ids == {}  # duplicate IMDb id dropped, film kept
    assert result.duplicate_imdb_ids_dropped == 1
    assert result.report.skipped == {"adult genre": 1}
    assert len(fake.queries) == 2 + 2  # 2 discovery + 4 films in batches of 2
    assert progress[-1] == "details: batch 2/2"
