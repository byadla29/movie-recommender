"""The two SPARQL queries we send, built only from strictly checked pieces.

Values are pasted into the query text, so every value is checked against a strict pattern
first (a language code like "te", an item id like "Q12345"). Anything else is refused: no
user input can change the shape of a query ("SPARQL injection").

Wikidata ids used (verified against the live service on 2026-12-19):
  Q11424 = film · P31 instance of · P364 original language · P218 ISO 639-1 code
  P136 genre · P495 country of origin · P297 ISO 3166-1 code · P577 publication date
  P291 place of publication · P2047 duration · P345 IMDb id
"""

import re

LANGUAGE_CODE = re.compile(r"^[a-z]{2,3}$")
ITEM_ID = re.compile(r"^Q[1-9][0-9]{0,11}$")
MAX_BATCH = 50  # one batch of details stays well under the service's 60-second limit


def _check(values: list[str], pattern: re.Pattern[str], what: str) -> None:
    for value in values:
        if not pattern.match(value):
            raise ValueError(f"not a valid {what}: {value!r}")


def top_films(language: str, limit: int) -> str:
    """Films whose original language is `language`, most Wikipedia editions first."""
    _check([language], LANGUAGE_CODE, "language code")
    if not 1 <= limit <= 10_000:
        raise ValueError("limit must be 1-10000")
    return f"""
SELECT ?film ?sitelinks WHERE {{
  ?lang wdt:P218 "{language}" .
  ?film wdt:P31 wd:Q11424 ; wdt:P364 ?lang ; wikibase:sitelinks ?sitelinks .
}}
ORDER BY DESC(?sitelinks) ?film
LIMIT {limit}"""


def film_details(item_ids: list[str], label_languages: list[str]) -> str:
    """Everything we import about these films, one row per (film, field, value).

    "Long" rows (instead of one wide row per film) avoid multiplying values: a film with 3
    genres and 4 dates would otherwise come back as 12 rows.
    """
    if not 1 <= len(item_ids) <= MAX_BATCH:
        raise ValueError(f"between 1 and {MAX_BATCH} items per query")
    _check(item_ids, ITEM_ID, "Wikidata item id")
    _check(label_languages, LANGUAGE_CODE, "language code")
    values = " ".join(f"wd:{item}" for item in item_ids)
    # "mul" = Wikidata's label for names that are the same in every language (often English
    # film titles nowadays), so it is always requested too.
    langs = ", ".join(f'"{code}"' for code in sorted({"en", "mul", *label_languages}))
    return f"""
SELECT ?film ?field ?value ?extra WHERE {{
  VALUES ?film {{ {values} }}
  {{ ?film rdfs:label ?value FILTER(LANG(?value) IN ({langs}))
     BIND("label" AS ?field) BIND(LANG(?value) AS ?extra) }}
  UNION {{ ?film schema:description ?value FILTER(LANG(?value) = "en")
     BIND("description" AS ?field) }}
  UNION {{ ?film wdt:P364/wdt:P218 ?value BIND("language" AS ?field) }}
  UNION {{ ?film wdt:P136 ?genre . ?genre rdfs:label ?value FILTER(LANG(?value) = "en")
     BIND("genre" AS ?field) }}
  UNION {{ ?film wdt:P495/wdt:P297 ?value BIND("country" AS ?field) }}
  UNION {{ ?film p:P577 ?statement .
     ?statement psv:P577 [ wikibase:timeValue ?value ; wikibase:timePrecision ?precision ] .
     OPTIONAL {{ ?statement pq:P291/wdt:P297 ?place }}
     BIND("date" AS ?field) BIND(CONCAT(STR(?precision), "|", COALESCE(?place, "")) AS ?extra) }}
  UNION {{ ?film p:P2047/psv:P2047 [ wikibase:quantityAmount ?value ; wikibase:quantityUnit ?unit ]
     BIND("duration" AS ?field) BIND(STR(?unit) AS ?extra) }}
  UNION {{ ?film wdt:P345 ?value BIND("imdb" AS ?field) }}
  UNION {{ ?film wikibase:sitelinks ?value BIND("sitelinks" AS ?field) }}
}}"""


def item_id(uri: str) -> str:
    """'http://www.wikidata.org/entity/Q123' -> 'Q123' (checked)."""
    item = uri.rsplit("/", 1)[-1]
    _check([item], ITEM_ID, "Wikidata item id")
    return item
