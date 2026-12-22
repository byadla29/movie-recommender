"""Turn Wikidata's raw rows for one film into a MovieRecord. Pure: no network, no database.

Rules (each one tested):
* Title: English label, else "mul" (Wikidata's shared label, now common for English
  titles), else the original-language label. No title at all -> skipped.
* Original title: the label in the film's original language (e.g. Telugu script), if it
  differs from the title.
* Dates: release_date only from a value precise to the DAY; release_year from any value
  precise to at least the year. The earliest wins (usually the premiere).
* Codes (languages, countries) outside our vocabulary are dropped and counted, never stored.
* Genres: Wikidata's English genre labels mapped to our 18 slugs; unknown labels are
  counted so the mapping can be improved. Pornographic/erotic films are skipped entirely.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from catalog_service.importing.records import MovieRecord
from catalog_service.vocabulary import Vocabulary

# Wikidata genre label -> our genre slugs. Built from the labels actually used by te/hi/ta
# films (measured 2026-12-19) plus common English-film labels.
GENRE_MAP: dict[str, tuple[str, ...]] = {
    "action film": ("action",),
    "action thriller": ("action", "thriller"),
    "action comedy film": ("action", "comedy"),
    "martial arts film": ("action",),
    "superhero film": ("action", "fantasy"),
    "swashbuckler film": ("action", "adventure"),
    "adventure film": ("adventure",),
    "disaster film": ("adventure",),
    "animated film": ("animation",),
    "animated feature film": ("animation",),
    "computer-animated film": ("animation",),
    "comedy film": ("comedy",),
    "black comedy film": ("comedy",),
    "buddy film": ("comedy",),
    "comedy drama": ("comedy", "drama"),
    "comedy horror": ("comedy", "horror"),
    "comedy thriller": ("comedy", "thriller"),
    "romantic comedy": ("romance", "comedy"),
    "romantic comedy film": ("romance", "comedy"),
    "crime film": ("crime",),
    "crime thriller film": ("crime", "thriller"),
    "crime drama film": ("crime", "drama"),
    "gangster film": ("crime",),
    "heist film": ("crime", "thriller"),
    "neo-noir": ("crime",),
    "film noir": ("crime",),
    "police procedural": ("crime",),
    "documentary film": ("documentary",),
    "drama film": ("drama",),
    "melodrama": ("drama",),
    "biographical film": ("drama", "history"),
    "coming-of-age film": ("drama",),
    "sport film": ("drama",),
    "romantic drama": ("romance", "drama"),
    "family film": ("family",),
    "children's film": ("family",),
    "fantasy film": ("fantasy",),
    "mythology": ("fantasy",),
    "historical film": ("history",),
    "historical drama film": ("history", "drama"),
    "horror film": ("horror",),
    "slasher film": ("horror",),
    "ghost film": ("horror",),
    "supernatural horror film": ("horror",),
    "musical film": ("music",),
    "dance film": ("music",),
    "mystery film": ("mystery",),
    "romance film": ("romance",),
    "romantic thriller": ("romance", "thriller"),
    "science fiction film": ("science-fiction",),
    "dystopian film": ("science-fiction",),
    "science fiction action film": ("science-fiction", "action"),
    "time-travel film": ("science-fiction",),
    "cyberpunk": ("science-fiction",),
    "thriller film": ("thriller",),
    "psychological thriller": ("thriller",),
    "political thriller film": ("thriller",),
    "erotic thriller": ("thriller",),
    "spy film": ("thriller",),
    "suspense film": ("thriller",),
    "war film": ("war",),
    "western film": ("western",),
}
ADULT_GENRES = {"pornographic film", "erotic film"}

# Wikidata labels sometimes carry a Wikipedia-style disambiguation note: "शूल (1999 फ़िल्म)",
# "దసరా (2022 సినిమా)" = "(1999 film)". It is not part of the name, so a final bracket is
# removed, but ONLY if it contains a word for "film" (a real "(Part 2)" stays).
FILM_WORDS = ("film", "movie", "फ़िल्म", "फिल्म", "चलचित्र", "సినిమా", "చిత్రం", "திரைப்படம்", "படம்", "சினிமா")
_TRAILING_NOTE = re.compile(r"\s*\(([^()]*)\)\s*$")


def clean_label(label: str) -> str:
    match = _TRAILING_NOTE.search(label)
    if match and any(word in match.group(1).lower() for word in FILM_WORDS):
        return label[: match.start()].strip()
    return label.strip()


MINUTE, SECOND, HOUR = "Q7727", "Q11574", "Q25235"  # duration units
DAY_PRECISION, YEAR_PRECISION = 11, 9


@dataclass
class MappingReport:
    """What was dropped and why, so nothing disappears silently."""

    skipped: Counter[str] = field(default_factory=Counter)  # reason -> films
    unmapped_genres: Counter[str] = field(default_factory=Counter)  # label -> films
    dropped_codes: Counter[str] = field(default_factory=Counter)  # "country XX" -> times


@dataclass
class FilmRows:
    """Raw rows of one film, grouped by field: field -> [(value, extra)]."""

    item: str
    fields: dict[str, list[tuple[str, str]]] = field(default_factory=dict)

    def add(self, name: str, value: str, extra: str) -> None:
        self.fields.setdefault(name, []).append((value, extra))

    def values(self, name: str) -> list[str]:
        return [value for value, _ in self.fields.get(name, [])]


def _labels(film: FilmRows) -> dict[str, str]:
    return {language: clean_label(value) for value, language in film.fields.get("label", [])}


def _date(value: str) -> date | None:
    """'2015-07-10T00:00:00Z' -> date; None for anything unusual (e.g. BCE, year 0)."""
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _runtime(film: FilmRows) -> int | None:
    for value, unit_uri in film.fields.get("duration", []):
        unit = unit_uri.rsplit("/", 1)[-1]
        factor = {MINUTE: 1.0, SECOND: 1 / 60, HOUR: 60.0}.get(unit)
        if factor is None:
            continue
        try:
            minutes = round(float(value) * factor)
        except ValueError:
            continue
        if 1 <= minutes <= 1000:
            return minutes
    return None


def _keep_known(
    codes: list[str], allowed: frozenset[str], kind: str, report: MappingReport
) -> list[str]:
    kept = []
    for code in codes:
        if code in allowed:
            kept.append(code)
        else:
            report.dropped_codes[f"{kind} {code}"] += 1
    return kept


def build_record(
    film: FilmRows,
    *,
    original_language: str,
    vocab: Vocabulary,
    report: MappingReport,
) -> MovieRecord | None:
    """The film as a MovieRecord, or None (with the reason counted in `report`)."""
    # Lower-case: Wikidata labels vary in case ("Western film" vs "western film").
    genre_labels = {label.lower() for label in film.values("genre")}
    if genre_labels & ADULT_GENRES:
        report.skipped["adult genre"] += 1
        return None

    labels = _labels(film)
    title = labels.get("en") or labels.get("mul") or labels.get(original_language)
    if not title or len(title) > 500:
        report.skipped["no usable title"] += 1
        return None
    original = labels.get(original_language)
    original_title = original if original and original != title and len(original) <= 500 else None

    exact_days: list[date] = []
    years: list[int] = []
    releases: dict[str, date | None] = {}
    for value, extra in film.fields.get("date", []):
        precision_text, _, place = extra.partition("|")
        day = _date(value)
        if day is None or not 1870 <= day.year <= 2100 or not precision_text.isdigit():
            continue
        precision = int(precision_text)
        if precision >= YEAR_PRECISION:
            years.append(day.year)
        exact = day if precision >= DAY_PRECISION else None
        if exact:
            exact_days.append(exact)
        if not place:
            continue
        if place not in vocab.countries:
            report.dropped_codes[f"country {place}"] += 1
        elif place not in releases:
            releases[place] = exact  # released there (date maybe unknown)
        else:
            known = releases[place]
            if exact is not None and (known is None or exact < known):
                releases[place] = exact  # keep the earliest exact day per country
    release_date = min(exact_days) if exact_days else None

    genres: set[str] = set()
    for label in genre_labels:
        if label in GENRE_MAP:
            genres.update(GENRE_MAP[label])
        else:
            report.unmapped_genres[label] += 1

    spoken = set(_keep_known(film.values("language"), vocab.languages, "language", report))
    spoken.add(original_language)  # it was found BY this language, so it is spoken in it
    countries = _keep_known(film.values("country"), vocab.countries, "country", report)

    description = next(iter(film.values("description")), None)
    imdb = next((v for v in film.values("imdb") if v.startswith("tt")), None)
    sitelinks = next(iter(film.values("sitelinks")), None)

    return MovieRecord(
        external_id=film.item,
        title=title,
        original_title=original_title,
        overview=description[:2000] if description else None,
        release_date=release_date,
        release_year=release_date.year if release_date else (min(years) if years else None),
        runtime_minutes=_runtime(film),
        original_language=original_language,
        genres=frozenset(genres),
        spoken_languages=frozenset(spoken),
        production_countries=frozenset(countries),
        releases=releases,
        metrics={"sitelinks": float(sitelinks)} if sitelinks else {},
        other_ids={"imdb": imdb} if imdb else {},
    )
