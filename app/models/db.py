"""Database table classes (SQLAlchemy).

Kept apart from app/models/api.py: those describe JSON replies, these describe
tables. No tables yet; request_log arrives in M2 (ADR-010). It never holds
bill data or personal fields.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Parent of every table class. Alembic reads Base.metadata to know the tables."""
