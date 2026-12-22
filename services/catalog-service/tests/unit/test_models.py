"""Fast checks on the table definitions. No database needed."""

from sqlalchemy import ForeignKeyConstraint

import catalog_service.models  # noqa: F401  (registers tables)
from catalog_service.db import Base

TABLES = Base.metadata.tables
MOVIE_CHILDREN = {
    "movie_genres",
    "movie_spoken_languages",
    "movie_countries",
    "external_ids",
    "source_metrics",
}


def _fks(table_name: str) -> list[ForeignKeyConstraint]:
    return [c for c in TABLES[table_name].constraints if isinstance(c, ForeignKeyConstraint)]


def test_expected_tables_exist() -> None:
    assert set(TABLES) == {"movies", "genres", "import_runs", *MOVIE_CHILDREN}


def test_movie_children_are_deleted_with_their_movie() -> None:
    for name in MOVIE_CHILDREN:
        [to_movies] = [fk for fk in _fks(name) if fk.referred_table.name == "movies"]
        assert to_movies.ondelete == "CASCADE", name


def test_a_genre_in_use_cannot_be_deleted() -> None:
    [to_genres] = [fk for fk in _fks("movie_genres") if fk.referred_table.name == "genres"]
    assert to_genres.ondelete == "RESTRICT"


def test_no_foreign_keys_point_outside_this_service() -> None:
    # Data ownership: catalog tables only ever reference other catalog tables.
    referenced = {fk.referred_table.name for name in TABLES for fk in _fks(name)}
    assert referenced <= set(TABLES)


def test_search_column_is_generated_by_postgres() -> None:
    column = TABLES["movies"].c.search_tsv
    assert column.computed is not None
    assert column.computed.persisted is True


def test_filter_columns_have_indexes() -> None:
    index_names = {index.name for table in TABLES.values() for index in table.indexes}
    assert {
        "ix_movies_search_tsv",
        "ix_movies_title_trgm",
        "ix_movies_updated_at_id",
        "ix_movie_genres_genre_slug_movie_id",
        "ix_movie_spoken_languages_language_code_movie_id",
        "ix_movie_countries_country_code_kind_movie_id",
    } <= index_names
