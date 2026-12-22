"""Catalog schema: movies, genres, spoken languages, countries, external ids, source metrics,
import runs. Also enables the pg_trgm extension for typo-tolerant title search.

Written by hand so every constraint and index is deliberate; an integration test compares it
with the ORM models in `catalog_service/models.py`.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-20
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEARCH_TSV_SQL = (
    "to_tsvector('simple'::regconfig, coalesce(title, '') || ' ' || coalesce(original_title, ''))"
)


def _timestamp(name: str) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _movie_id() -> sa.Column[uuid.UUID]:
    return sa.Column("movie_id", postgresql.UUID(as_uuid=True), nullable=False)


def _movie_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["movie_id"], ["movies.id"], name=f"fk_{table}_movie_id_movies", ondelete="CASCADE"
    )


def upgrade() -> None:
    # Trigram matching ("baahu" ≈ "Baahubali"). pg_trgm is a *trusted* extension, so the
    # database owner (catalog_svc) may enable it without being a superuser.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "movies",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("original_title", sa.Text(), nullable=True),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column("runtime_minutes", sa.SmallInteger(), nullable=True),
        sa.Column("original_language", sa.String(3), nullable=True),
        sa.Column("poster_path", sa.Text(), nullable=True),
        sa.Column("adult", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "search_tsv",
            postgresql.TSVECTOR(),
            sa.Computed(SEARCH_TSV_SQL, persisted=True),
            nullable=False,
        ),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_movies"),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 500", name="ck_movies_title_length"),
        sa.CheckConstraint("runtime_minutes BETWEEN 1 AND 1000", name="ck_movies_runtime_range"),
        sa.CheckConstraint(
            "original_language ~ '^[a-z]{2,3}$'", name="ck_movies_original_language_format"
        ),
        sa.CheckConstraint(
            "poster_path ~ '^/[A-Za-z0-9._-]{1,200}$'", name="ck_movies_poster_path_format"
        ),
    )
    op.create_index("ix_movies_search_tsv", "movies", ["search_tsv"], postgresql_using="gin")
    op.create_index(
        "ix_movies_title_trgm",
        "movies",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index("ix_movies_updated_at_id", "movies", ["updated_at", "id"])

    op.create_table(
        "genres",
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("slug", name="pk_genres"),
        sa.CheckConstraint("slug ~ '^[a-z]+(-[a-z]+)*$'", name="ck_genres_slug_format"),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_genres_name_length"),
    )

    op.create_table(
        "movie_genres",
        _movie_id(),
        sa.Column("genre_slug", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("movie_id", "genre_slug", name="pk_movie_genres"),
        _movie_fk("movie_genres"),
        sa.ForeignKeyConstraint(
            ["genre_slug"],
            ["genres.slug"],
            name="fk_movie_genres_genre_slug_genres",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_movie_genres_genre_slug_movie_id", "movie_genres", ["genre_slug", "movie_id"]
    )

    op.create_table(
        "movie_spoken_languages",
        _movie_id(),
        sa.Column("language_code", sa.String(3), nullable=False),
        sa.PrimaryKeyConstraint("movie_id", "language_code", name="pk_movie_spoken_languages"),
        _movie_fk("movie_spoken_languages"),
        sa.CheckConstraint(
            "language_code ~ '^[a-z]{2,3}$'",
            name="ck_movie_spoken_languages_language_code_format",
        ),
    )
    op.create_index(
        "ix_movie_spoken_languages_language_code_movie_id",
        "movie_spoken_languages",
        ["language_code", "movie_id"],
    )

    op.create_table(
        "movie_countries",
        _movie_id(),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("movie_id", "country_code", "kind", name="pk_movie_countries"),
        _movie_fk("movie_countries"),
        sa.CheckConstraint(
            "country_code ~ '^[A-Z]{2}$'", name="ck_movie_countries_country_code_format"
        ),
        sa.CheckConstraint(
            "kind IN ('production', 'release')", name="ck_movie_countries_kind_known"
        ),
        sa.CheckConstraint(
            "kind = 'release' OR release_date IS NULL",
            name="ck_movie_countries_date_only_for_release",
        ),
    )
    op.create_index(
        "ix_movie_countries_country_code_kind_movie_id",
        "movie_countries",
        ["country_code", "kind", "movie_id"],
    )

    op.create_table(
        "external_ids",
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        _movie_id(),
        sa.PrimaryKeyConstraint("source", "external_id", name="pk_external_ids"),
        _movie_fk("external_ids"),
        sa.UniqueConstraint("movie_id", "source", name="uq_external_ids_movie_id_source"),
        sa.CheckConstraint(
            "source IN ('tmdb', 'movielens', 'imdb', 'wikidata', 'fixture')",
            name="ck_external_ids_source_known",
        ),
        sa.CheckConstraint(
            "length(external_id) BETWEEN 1 AND 64", name="ck_external_ids_external_id_length"
        ),
    )

    op.create_table(
        "source_metrics",
        _movie_id(),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("movie_id", "source", "metric", name="pk_source_metrics"),
        _movie_fk("source_metrics"),
        sa.CheckConstraint(
            "source IN ('tmdb', 'movielens', 'fixture')", name="ck_source_metrics_source_known"
        ),
        sa.CheckConstraint(
            "metric ~ '^[a-z][a-z_]{0,39}$'", name="ck_source_metrics_metric_format"
        ),
        sa.CheckConstraint(
            "value <> 'NaN'::float8 AND value <> 'Infinity'::float8 "
            "AND value <> '-Infinity'::float8",
            name="ck_source_metrics_value_finite",
        ),
    )

    op.create_table(
        "import_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'running'"), nullable=False),
        _timestamp("started_at"),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inserted", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("updated", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("skipped", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("license_note", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_import_runs"),
        sa.CheckConstraint(
            "source IN ('tmdb', 'movielens', 'fixture')", name="ck_import_runs_source_known"
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name="ck_import_runs_status_known"
        ),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)",
            name="ck_import_runs_finished_matches_status",
        ),
        sa.CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at",
            name="ck_import_runs_finish_after_start",
        ),
        sa.CheckConstraint(
            "inserted >= 0 AND updated >= 0 AND skipped >= 0",
            name="ck_import_runs_counts_not_negative",
        ),
        sa.CheckConstraint(
            "length(license_note) >= 10", name="ck_import_runs_license_note_present"
        ),
    )


def downgrade() -> None:
    # Children first: they reference movies / genres.
    for table in (
        "import_runs",
        "source_metrics",
        "external_ids",
        "movie_countries",
        "movie_spoken_languages",
        "movie_genres",
        "genres",
        "movies",
    ):
        op.drop_table(table)
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
