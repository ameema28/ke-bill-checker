"""Baseline: an empty database with no tables yet.

Running it only creates Alembic's own alembic_version table, which records
which revision the database is at. request_log arrives in M2 as revision 0002.

Revision ID: 0001
Revises:
Create Date: 2026-12-24
"""

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
