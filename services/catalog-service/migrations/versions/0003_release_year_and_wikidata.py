"""Release year + Wikidata as a data source (step 3.5a, see docs/adr/0002).

* movies.release_year: many films are only known to the YEAR (Wikidata: half of the top
  Telugu films). Storing "2015-01-01" for "sometime in 2015" would be false, so:
  release_date = exact day only; release_year = always when known; they must agree.
  Existing rows are back-filled from release_date.
* 'wikidata' becomes an allowed source for source_metrics and import_runs.
* Fixes the names of all CHECK constraints made by 0002. Migration 0002 passed full names
  (e.g. "ck_movies_title_length") and the naming convention prefixed them AGAIN, giving
  "ck_movies_ck_movies_title_length" (one was even cut off at Postgres' 63-character
  limit). The rules always worked; only the names were wrong. 0002 is already applied, so
  it is not edited; this migration renames. op.f() below marks names as final.

Downgrade note: it fails (instead of silently deleting data) if Wikidata metrics or import
runs exist; remove those first if you really want to go back.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_SOURCES = "('tmdb', 'movielens', 'fixture')"
NEW_SOURCES = "('tmdb', 'movielens', 'fixture', 'wikidata')"

# (table, name 0002 actually created, intended name). Listed by hand to be reviewable.
CHECK_RENAMES = [
    (
        "external_ids",
        "ck_external_ids_ck_external_ids_external_id_length",
        "ck_external_ids_external_id_length",
    ),
    (
        "external_ids",
        "ck_external_ids_ck_external_ids_source_known",
        "ck_external_ids_source_known",
    ),
    ("genres", "ck_genres_ck_genres_name_length", "ck_genres_name_length"),
    ("genres", "ck_genres_ck_genres_slug_format", "ck_genres_slug_format"),
    (
        "import_runs",
        "ck_import_runs_ck_import_runs_counts_not_negative",
        "ck_import_runs_counts_not_negative",
    ),
    (
        "import_runs",
        "ck_import_runs_ck_import_runs_finish_after_start",
        "ck_import_runs_finish_after_start",
    ),
    (
        "import_runs",
        "ck_import_runs_ck_import_runs_finished_matches_status",
        "ck_import_runs_finished_matches_status",
    ),
    (
        "import_runs",
        "ck_import_runs_ck_import_runs_license_note_present",
        "ck_import_runs_license_note_present",
    ),
    ("import_runs", "ck_import_runs_ck_import_runs_source_known", "ck_import_runs_source_known"),
    ("import_runs", "ck_import_runs_ck_import_runs_status_known", "ck_import_runs_status_known"),
    (
        "movie_countries",
        "ck_movie_countries_ck_movie_countries_country_code_format",
        "ck_movie_countries_country_code_format",
    ),
    (
        "movie_countries",
        "ck_movie_countries_ck_movie_countries_date_only_for_release",
        "ck_movie_countries_date_only_for_release",
    ),
    (
        "movie_countries",
        "ck_movie_countries_ck_movie_countries_kind_known",
        "ck_movie_countries_kind_known",
    ),
    (
        "movie_spoken_languages",
        "ck_movie_spoken_languages_ck_movie_spoken_languages_lan_6c24",
        "ck_movie_spoken_languages_language_code_format",
    ),
    (
        "movies",
        "ck_movies_ck_movies_original_language_format",
        "ck_movies_original_language_format",
    ),
    ("movies", "ck_movies_ck_movies_poster_path_format", "ck_movies_poster_path_format"),
    ("movies", "ck_movies_ck_movies_runtime_range", "ck_movies_runtime_range"),
    ("movies", "ck_movies_ck_movies_title_length", "ck_movies_title_length"),
    (
        "source_metrics",
        "ck_source_metrics_ck_source_metrics_metric_format",
        "ck_source_metrics_metric_format",
    ),
    (
        "source_metrics",
        "ck_source_metrics_ck_source_metrics_source_known",
        "ck_source_metrics_source_known",
    ),
    (
        "source_metrics",
        "ck_source_metrics_ck_source_metrics_value_finite",
        "ck_source_metrics_value_finite",
    ),
]


def _rename(table: str, old: str, new: str) -> None:
    op.execute(f'ALTER TABLE {table} RENAME CONSTRAINT "{old}" TO "{new}"')


def _replace_source_check(table: str, sources: str) -> None:
    name = op.f(f"ck_{table}_source_known")
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, f"source IN {sources}")


def upgrade() -> None:
    for table, old, new in CHECK_RENAMES:
        _rename(table, old, new)

    op.add_column("movies", sa.Column("release_year", sa.SmallInteger(), nullable=True))
    op.execute(
        "UPDATE movies SET release_year = EXTRACT(YEAR FROM release_date)::smallint "
        "WHERE release_date IS NOT NULL"
    )
    # op.f() = "this is the final name": the naming convention must not prefix it again.
    op.create_check_constraint(
        op.f("ck_movies_release_year_range"), "movies", "release_year BETWEEN 1870 AND 2100"
    )
    op.create_check_constraint(
        op.f("ck_movies_release_year_matches_date"),
        "movies",
        # IS NOT NULL matters: NULL = 2015 is "unknown", and a CHECK only rejects "false".
        "release_date IS NULL OR "
        "(release_year IS NOT NULL AND release_year = EXTRACT(YEAR FROM release_date))",
    )
    for table in ("source_metrics", "import_runs"):
        _replace_source_check(table, NEW_SOURCES)


def downgrade() -> None:
    for table in ("source_metrics", "import_runs"):
        _replace_source_check(table, OLD_SOURCES)
    op.drop_constraint(op.f("ck_movies_release_year_matches_date"), "movies", type_="check")
    op.drop_constraint(op.f("ck_movies_release_year_range"), "movies", type_="check")
    op.drop_column("movies", "release_year")
    for table, old, new in CHECK_RENAMES:
        _rename(table, new, old)  # back to exactly what 0002 created
