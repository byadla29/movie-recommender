"""The `catalog` command's error paths that never reach the database."""

import json
from pathlib import Path

import pytest

from catalog_service import cli


def test_invalid_fixture_file_fails_before_touching_the_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_database() -> None:
        raise AssertionError("the database must not be used for an invalid file")

    monkeypatch.setattr(cli, "get_engine", no_database)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"fixture_set": "fictional-movies"}), encoding="utf-8")

    exit_code = cli.run(["import-fixtures", "--file", str(bad)])

    assert exit_code == 1
    error_output = capsys.readouterr().err
    assert "Fixture file rejected" in error_output
    assert "- movies: Field required" in error_output


def test_missing_file_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = cli.run(["import-fixtures", "--file", str(tmp_path / "missing.json")])

    assert exit_code == 1
    assert "Cannot read fixture file" in capsys.readouterr().err


def test_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as caught:
        cli.run(["import-everything"])

    assert caught.value.code == 2


def test_wikidata_import_needs_a_contact_before_any_network_call(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WIKIDATA_CONTACT", raising=False)

    def no_network(*_: object, **__: object) -> None:
        raise AssertionError("must not contact Wikidata without a contact")

    monkeypatch.setattr(cli, "SparqlClient", no_network)

    exit_code = cli.run(["import-wikidata", "--max-per-language", "5", "--dry-run"])

    assert exit_code == 1
    assert "WIKIDATA_CONTACT is not set" in capsys.readouterr().err


@pytest.mark.parametrize(
    "arguments",
    [
        ["--languages", "xx"],
        ["--languages", ""],
        ["--max-per-language", "0"],
        ["--max-per-language", "5001"],
    ],
)
def test_wikidata_import_rejects_bad_arguments(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        cli.run(["import-wikidata", *arguments])

    assert caught.value.code == 2
