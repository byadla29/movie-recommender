"""How a MovieRecord becomes movie columns (pure: no database)."""

from datetime import date

from catalog_service.importing.records import MovieRecord
from catalog_service.importing.writer import _columns


def test_an_exact_date_decides_the_year() -> None:
    record = MovieRecord(
        external_id="x",
        title="x",
        original_language="te",
        release_date=date(2015, 7, 10),
        release_year=1999,
    )

    columns = _columns(record)

    assert (columns["release_date"], columns["release_year"]) == (date(2015, 7, 10), 2015)


def test_a_year_alone_is_kept_without_inventing_a_date() -> None:
    record = MovieRecord(external_id="x", title="x", original_language="te", release_year=2015)

    columns = _columns(record)

    assert (columns["release_date"], columns["release_year"]) == (None, 2015)
