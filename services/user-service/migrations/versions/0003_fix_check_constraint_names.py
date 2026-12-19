"""Repair the names of the CHECK constraints created by 0002 (renames only).

Migration 0002 passed full names (e.g. "ck_users_user_sub_length") and the naming convention
prefixed them AGAIN, so Postgres got "ck_users_ck_users_user_sub_length". The rules always
worked; only the names were wrong. Found in catalog-service (step 3.5a); same bug here.
0002 is already applied, so it is not edited: this migration renames, nothing else.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, name 0002 actually created, intended name). Listed by hand to be reviewable.
CHECK_RENAMES = [
    ("users", "ck_users_ck_users_user_sub_length", "ck_users_user_sub_length"),
    (
        "user_preferences",
        "ck_user_preferences_ck_user_preferences_country_code_format",
        "ck_user_preferences_country_code_format",
    ),
    (
        "user_preferences",
        "ck_user_preferences_ck_user_preferences_region_code_format",
        "ck_user_preferences_region_code_format",
    ),
    (
        "user_preferences",
        "ck_user_preferences_ck_user_preferences_region_in_country",
        "ck_user_preferences_region_in_country",
    ),
    (
        "user_languages",
        "ck_user_languages_ck_user_languages_language_code_format",
        "ck_user_languages_language_code_format",
    ),
    (
        "user_languages",
        "ck_user_languages_ck_user_languages_rank_range",
        "ck_user_languages_rank_range",
    ),
    (
        "user_genres",
        "ck_user_genres_ck_user_genres_genre_slug_format",
        "ck_user_genres_genre_slug_format",
    ),
    (
        "user_consents",
        "ck_user_consents_ck_user_consents_purpose_known",
        "ck_user_consents_purpose_known",
    ),
]


def _rename(table: str, old: str, new: str) -> None:
    op.execute(f'ALTER TABLE {table} RENAME CONSTRAINT "{old}" TO "{new}"')


def upgrade() -> None:
    for table, old, new in CHECK_RENAMES:
        _rename(table, old, new)


def downgrade() -> None:
    for table, old, new in CHECK_RENAMES:
        _rename(table, new, old)  # back to exactly what 0002 created
