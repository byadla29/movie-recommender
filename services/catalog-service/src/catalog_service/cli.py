"""`catalog` command-line tool (installed by `uv sync`, also inside the Docker image).

    uv run catalog import-fixtures                 # the bundled fictional movies
    uv run catalog import-fixtures --file my.json  # another fixture file, same format

Exit codes: 0 success, 1 invalid input or failed import, 2 bad command-line usage.
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from catalog_service.db import get_engine
from catalog_service.importing.fixtures import FixtureError, load_fixture
from catalog_service.importing.runner import import_movies
from catalog_service.logging_config import configure_logging
from catalog_service.settings import get_settings
from catalog_service.vocabulary import load_vocabulary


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

    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    try:
        with Session(get_engine()) as session:
            summary = import_movies(
                session,
                source="fixture",
                license_note=fixture.license_note,
                as_of=fixture.as_of,
                records=fixture.records,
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


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="catalog", description="catalog-service admin tasks")
    commands = parser.add_subparsers(dest="command", required=True)
    fixtures = commands.add_parser(
        "import-fixtures", help="load the fictional test movies (safe to run again)"
    )
    fixtures.add_argument("--file", type=Path, help="fixture JSON (default: bundled file)")

    args = parser.parse_args(argv)  # exits with code 2 on bad usage
    if args.command == "import-fixtures":
        return _import_fixtures(args.file)
    return 2  # pragma: no cover (argparse rejects unknown commands)


def main() -> None:
    raise SystemExit(run(sys.argv[1:]))
