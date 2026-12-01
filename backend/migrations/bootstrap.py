"""Initial schema for a fresh Compose volume."""
from sqlalchemy import inspect, text

from src.models.account import Account
from src.models.audit import Event
from src.models.dataset import Dataset
from src.models.judgement import BlindBatch, BlindTrial, JudgementState
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Run, Review, Event, JudgementState, BlindBatch, BlindTrial)


def _ensure_columns(engine):
    """对早期卷上的表补列（create_all 不会改写已存在的表）。"""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "runs" in tables:
        columns = {column["name"] for column in inspector.get_columns("runs")}
        if "judgement_version" not in columns:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE runs ADD COLUMN judgement_version VARCHAR(40) "
                    "NOT NULL DEFAULT 'judge-v1'"
                ))


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
    _ensure_columns(engine)
