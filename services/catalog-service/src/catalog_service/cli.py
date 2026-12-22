"""`catalog` command-line tool (installed by `uv sync`, also inside the Docker image).

    uv run catalog import-fixtures                 # the bundled fictional movies
    uv run catalog import-fixtures --file my.json  # another fixture file, same format
    uv run catalog import-wikidata --languages te,hi,ta,en --max-per-language 1250
    uv run catalog import-wikidata --max-per-language 20 --dry-run   # fetch + check only

Exit codes: 0 success, 1 invalid input or failed import, 2 bad command-line usage.
"""

import argparse
import logging
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from catalog_service.db import get_engine
from catalog_service.importing.fixtures import FixtureError, load_fixture
from catalog_service.importing.records import MovieRecord
from catalog_service.importing.runner import import_movies
from catalog_service.importing.wikidata.client import SparqlClient, WikidataError
from catalog_service.importing.wikidata.fetch import fetch_films
from catalog_service.logging_config import configure_logging
from catalog_service.settings import get_settings
from catalog_service.vocabulary import load_vocabulary

MAX_PER_LANGUAGE = 5000  # a hard cap: we import a bounded catalog, never "everything"
WIKIDATA_LICENSE_NOTE = (
    "Wikidata (wikidata.org) structured data, CC0 1.0 public domain dedication; fetched via "
    "query.wikidata.org with a contact in the User-Agent; see docs/adr/0002"
)


def _import_fixtures(file: Path | None) -> int:
    # Validate everything first: an invalid file never opens a database connection.
    try:
        fixture = load_fixture(file)
    except FixtureError as error:
        print(f"Fixture file rejected ({len(error.problems)} problem(s)):", file=sys.stderr)
        for problem in error.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Cannot read fixture file: {error.strerror}", file=sys.stderr)
        return 1

    configure_logging(get_settings().service_name, get_settings().log_level)
    return _write("fixture", fixture.license_note, fixture.as_of, fixture.records)


def _write(source: str, license_note: str, as_of: datetime, records: list[MovieRecord]) -> int:
    """Write validated records in one all-or-nothing import run; print the outcome."""
    try:
        with Session(get_engine()) as session:
            summary = import_movies(
                session,
                source=source,
                license_note=license_note,
                as_of=as_of,
                records=records,
                genre_names=load_vocabulary().genre_names,
            )
    except Exception as error:  # details are in the JSON log line written by the runner
        print(f"Import failed ({type(error).__name__}); see the log above.", file=sys.stderr)
        return 1

    print(
        f"Import run {summary.run_id} succeeded: {summary.inserted} inserted, "
        f"{summary.updated} updated, {summary.skipped} already up to date."
    )
    return 0


def _languages(text: str) -> list[str]:
    codes = list(dict.fromkeys(code.strip() for code in text.split(",") if code.strip()))
    unknown = [code for code in codes if code not in load_vocabulary().languages]
    if not codes or unknown:
        raise argparse.ArgumentTypeError(f"use language codes from our vocabulary: {unknown}")
    return codes


def _max_per_language(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= MAX_PER_LANGUAGE:
        raise argparse.ArgumentTypeError(f"must be a whole number from 1 to {MAX_PER_LANGUAGE}")
    return int(text)


def _import_wikidata(languages: list[str], max_per_language: int, dry_run: bool) -> int:
    settings = get_settings()
    if settings.wikidata_contact is None or not settings.wikidata_contact.get_secret_value():
        print(
            "WIKIDATA_CONTACT is not set. Wikimedia requires a contact (your email or a URL) "
            "in every automated request; add it to .env.",
            file=sys.stderr,
        )
        return 1
    configure_logging(settings.service_name, settings.log_level)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no per-request lines

    as_of = datetime.now(UTC)
    started = time.monotonic()

    def progress(message: str) -> None:
        print(f"  [{time.monotonic() - started:5.0f} s] {message}", file=sys.stderr, flush=True)

    try:
        with SparqlClient(
            endpoint=settings.wikidata_sparql_url,
            contact=settings.wikidata_contact.get_secret_value(),
        ) as client:
            result = fetch_films(
                client,
                languages=languages,
                max_per_language=max_per_language,
                vocab=load_vocabulary(),
                progress=progress,
            )
            requests = client.requests_sent
    except WikidataError as error:
        print(f"Wikidata: {error} Nothing was written.", file=sys.stderr)
        return 1

    report = result.report
    print(
        f"Fetched in {time.monotonic() - started:.0f} s with {requests} requests: "
        f"found {result.found_per_language}; {len(result.records)} films usable; "
        f"skipped {dict(report.skipped) or 'none'}; "
        f"{result.duplicates_across_languages} found under two languages (kept once); "
        f"{result.duplicate_imdb_ids_dropped} duplicate IMDb ids dropped."
    )
    if report.unmapped_genres:
        top = ", ".join(f"{label} ({n})" for label, n in report.unmapped_genres.most_common(8))
        print(f"Genre labels without a mapping (ignored): {top}")
    if report.dropped_codes:
        top = ", ".join(f"{code} ({n})" for code, n in report.dropped_codes.most_common(8))
        print(f"Codes outside our vocabulary (dropped): {top}")
    if dry_run:
        print("Dry run: nothing was written.")
        return 0
    return _write("wikidata", WIKIDATA_LICENSE_NOTE, as_of, result.records)


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="catalog", description="catalog-service admin tasks")
    commands = parser.add_subparsers(dest="command", required=True)
    fixtures = commands.add_parser(
        "import-fixtures", help="load the fictional test movies (safe to run again)"
    )
    fixtures.add_argument("--file", type=Path, help="fixture JSON (default: bundled file)")
    wikidata = commands.add_parser(
        "import-wikidata", help="load real films from Wikidata, CC0 (safe to run again)"
    )
    wikidata.add_argument(
        "--languages",
        type=_languages,
        default=["te", "hi", "ta", "en"],
        help="original languages, comma-separated (default: te,hi,ta,en)",
    )
    wikidata.add_argument(
        "--max-per-language",
        type=_max_per_language,
        metavar=f"1-{MAX_PER_LANGUAGE}",
        default=1250,
        help="most-covered films to take per language (default: 1250)",
    )
    wikidata.add_argument("--dry-run", action="store_true", help="fetch and check, write nothing")

    args = parser.parse_args(argv)  # exits with code 2 on bad usage
    if args.command == "import-fixtures":
        return _import_fixtures(args.file)
    if args.command == "import-wikidata":
        return _import_wikidata(args.languages, args.max_per_language, args.dry_run)
    return 2  # pragma: no cover (argparse rejects unknown commands)


def main() -> None:
    raise SystemExit(run(sys.argv[1:]))
