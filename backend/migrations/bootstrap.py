"""Initial schema for a fresh Compose volume."""
from sqlalchemy import inspect, text

from src.models.account import Account
from src.models.audit import Event
from src.models.dataset import Dataset
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Run, Review, Event)

# 旧数据卷的增量列：(表, 列, DDL)
ADDITIVE = (
    ("runs", "base_run_id", "ALTER TABLE runs ADD COLUMN base_run_id VARCHAR(36) NULL"),
)


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
    with engine.begin() as conn:
        existing = {table: {column["name"] for column in inspect(conn).get_columns(table)}
                    for table, _, _ in ADDITIVE}
        for table, column, ddl in ADDITIVE:
            if column not in existing[table]:
                conn.execute(text(ddl))
