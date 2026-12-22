"""ORM models: the Python view of catalog-service's tables in `catalog_db`.

Migration `0002_catalog_schema.py` creates them; an integration test checks that models and
migrations never drift apart.

Design notes (see docs/database-design.md §3):
* `movies` holds facts about a film. Lists (genres, spoken languages, countries) live in
  their own tables, one row per item: a film can have many genres, a genre many films.
* Where a fact came from is never lost: `external_ids` (TMDB id, fixture id, ...),
  `source_metrics` (e.g. TMDB popularity + when we read it) and `import_runs` (which import,
  under which licence terms).
* The database checks the *format* of codes; whether a code is in our vocabulary
  (contracts/vocab) is checked by the import code, like in user-service.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from catalog_service.db import Base

# Where catalog data can come from. "fixture" = our own fictional test movies.
EXTERNAL_ID_SOURCES = ("tmdb", "movielens", "imdb", "wikidata", "fixture")
# "tmdb" stays allowed by the schema but is not imported (TMDB terms: docs/adr/0002).
METRIC_SOURCES = ("tmdb", "movielens", "fixture", "wikidata")
IMPORT_SOURCES = ("tmdb", "movielens", "fixture", "wikidata")
COUNTRY_KINDS = ("production", "release")
IMPORT_STATUSES = ("running", "succeeded", "failed")

LANGUAGE_CODE_CHECK = "~ '^[a-z]{2,3}$'"
COUNTRY_CODE_CHECK = "~ '^[A-Z]{2}$'"
GENRE_SLUG_CHECK = "~ '^[a-z]+(-[a-z]+)*$'"

# Words of the title and original title, for full-text search. 'simple' = no language-specific
# stemming: titles span many languages, and an English stemmer would mangle Telugu titles.
SEARCH_TSV_SQL = (
    "to_tsvector('simple'::regconfig, coalesce(title, '') || ' ' || coalesce(original_title, ''))"
)


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def _movie_fk(*, primary_key: bool = True) -> Mapped[uuid.UUID]:
    """Child rows disappear with their movie (ON DELETE CASCADE)."""
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("movies.id", ondelete="CASCADE"),
        primary_key=primary_key,
    )


def _timestamp(*, on_update: bool = False) -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now() if on_update else None,
    )


class Movie(Base):
    __tablename__ = "movies"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 500", name="title_length"),
        CheckConstraint("runtime_minutes BETWEEN 1 AND 1000", name="runtime_range"),
        CheckConstraint("release_year BETWEEN 1870 AND 2100", name="release_year_range"),
        # release_date = exact day only; release_year = known year. They must agree.
        # "IS NOT NULL" matters: NULL = 2015 is "unknown", and a CHECK only rejects "false".
        CheckConstraint(
            "release_date IS NULL OR "
            "(release_year IS NOT NULL AND release_year = EXTRACT(YEAR FROM release_date))",
            name="release_year_matches_date",
        ),
        CheckConstraint(
            f"original_language {LANGUAGE_CODE_CHECK}", name="original_language_format"
        ),
        # Only a provider-relative file path like "/abc123.jpg", never a full URL: we build
        # image URLs ourselves at read time, so stored data can't point users elsewhere.
        CheckConstraint("poster_path ~ '^/[A-Za-z0-9._-]{1,200}$'", name="poster_path_format"),
        Index("ix_movies_search_tsv", "search_tsv", postgresql_using="gin"),
        Index(
            "ix_movies_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
        Index("ix_movies_updated_at_id", "updated_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    title: Mapped[str] = mapped_column(Text)
    original_title: Mapped[str | None] = mapped_column(Text)
    overview: Mapped[str | None] = mapped_column(Text)
    release_date: Mapped[date | None] = mapped_column(Date)  # only when known to the day
    release_year: Mapped[int | None] = mapped_column(SmallInteger)
    runtime_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    original_language: Mapped[str | None] = mapped_column(String(3))
    poster_path: Mapped[str | None] = mapped_column(Text)
    adult: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Filled in by Postgres from title + original_title on every insert/update.
    search_tsv: Mapped[str] = mapped_column(TSVECTOR, Computed(SEARCH_TSV_SQL, persisted=True))
    created_at: Mapped[datetime] = _timestamp()
    updated_at: Mapped[datetime] = _timestamp(on_update=True)


class Genre(Base):
    """Our genre vocabulary (contracts/vocab/genres.v1.json), stored so movies can point at it."""

    __tablename__ = "genres"
    __table_args__ = (
        CheckConstraint(f"slug {GENRE_SLUG_CHECK}", name="slug_format"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
    )

    slug: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)


class MovieGenre(Base):
    __tablename__ = "movie_genres"
    __table_args__ = (Index("ix_movie_genres_genre_slug_movie_id", "genre_slug", "movie_id"),)

    movie_id: Mapped[uuid.UUID] = _movie_fk()
    # RESTRICT: a genre that movies still use can't be deleted by accident.
    genre_slug: Mapped[str] = mapped_column(
        Text, ForeignKey("genres.slug", ondelete="RESTRICT"), primary_key=True
    )


class MovieSpokenLanguage(Base):
    """Languages spoken in the film. The ORIGINAL language is `movies.original_language`."""

    __tablename__ = "movie_spoken_languages"
    __table_args__ = (
        CheckConstraint(f"language_code {LANGUAGE_CODE_CHECK}", name="language_code_format"),
        Index("ix_movie_spoken_languages_language_code_movie_id", "language_code", "movie_id"),
    )

    movie_id: Mapped[uuid.UUID] = _movie_fk()
    language_code: Mapped[str] = mapped_column(String(3), primary_key=True)


class MovieCountry(Base):
    """Production countries, and countries with a known release (optionally with its date)."""

    __tablename__ = "movie_countries"
    __table_args__ = (
        CheckConstraint(f"country_code {COUNTRY_CODE_CHECK}", name="country_code_format"),
        CheckConstraint(f"kind IN {_in(COUNTRY_KINDS)}", name="kind_known"),
        CheckConstraint("kind = 'release' OR release_date IS NULL", name="date_only_for_release"),
        Index("ix_movie_countries_country_code_kind_movie_id", "country_code", "kind", "movie_id"),
    )

    movie_id: Mapped[uuid.UUID] = _movie_fk()
    country_code: Mapped[str] = mapped_column(String(2), primary_key=True)
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    release_date: Mapped[date | None] = mapped_column(Date)


class ExternalId(Base):
    """This movie's ID at another source. Lets re-imports find the same movie (no duplicates)."""

    __tablename__ = "external_ids"
    __table_args__ = (
        CheckConstraint(f"source IN {_in(EXTERNAL_ID_SOURCES)}", name="source_known"),
        CheckConstraint("length(external_id) BETWEEN 1 AND 64", name="external_id_length"),
        UniqueConstraint("movie_id", "source"),  # at most one ID per source per movie
    )

    # The primary key is (source, external_id): "TMDB 12345" can belong to only one movie.
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    external_id: Mapped[str] = mapped_column(Text, primary_key=True)
    movie_id: Mapped[uuid.UUID] = _movie_fk(primary_key=False)


class SourceMetric(Base):
    """A number a source says about a movie (e.g. TMDB popularity), with WHO said it and WHEN.

    Kept per source on purpose: we never mix "TMDB popularity" and "MovieLens rating count"
    into one anonymous number, so the UI can label every signal honestly.
    """

    __tablename__ = "source_metrics"
    __table_args__ = (
        CheckConstraint(f"source IN {_in(METRIC_SOURCES)}", name="source_known"),
        CheckConstraint("metric ~ '^[a-z][a-z_]{0,39}$'", name="metric_format"),
        # Postgres floats can hold NaN and ±Infinity; a metric must be a real number.
        CheckConstraint(
            "value <> 'NaN'::float8 AND value <> 'Infinity'::float8 "
            "AND value <> '-Infinity'::float8",
            name="value_finite",
        ),
    )

    movie_id: Mapped[uuid.UUID] = _movie_fk()
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    metric: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ImportRun(Base):
    """One run of an import command: what it did, and under which licence terms."""

    __tablename__ = "import_runs"
    __table_args__ = (
        CheckConstraint(f"source IN {_in(IMPORT_SOURCES)}", name="source_known"),
        CheckConstraint(f"status IN {_in(IMPORT_STATUSES)}", name="status_known"),
        # "running" exactly when it hasn't finished; a finished run can't end before it began.
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)", name="finished_matches_status"
        ),
        CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at", name="finish_after_start"
        ),
        CheckConstraint(
            "inserted >= 0 AND updated >= 0 AND skipped >= 0", name="counts_not_negative"
        ),
        CheckConstraint("length(license_note) >= 10", name="license_note_present"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    source: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'running'"))
    started_at: Mapped[datetime] = _timestamp()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    inserted: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    updated: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    skipped: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # e.g. "TMDB API terms reviewed 2026-11-20; non-commercial; attribution shown"
    license_note: Mapped[str] = mapped_column(Text)
