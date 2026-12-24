"""request_log: one row per AI try, for the daily cap and per-minute limit.

Must match RequestLog in app/models/db.py (a Postgres test compares them).
No bill data, file name or IP address is stored (ADR-018).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-24
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "request_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True),
    )
    op.create_index("ix_request_log_created_at", "request_log", ["created_at"])


def downgrade() -> None:
    # Drops the log and its history: run only on purpose (e.g. a test database).
    op.drop_index("ix_request_log_created_at", table_name="request_log")
    op.drop_table("request_log")
