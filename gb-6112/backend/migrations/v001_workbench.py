from sqlalchemy import text

from src.models import audit, cases, handovers, labels, locks, reviews, runs, users  # Register the tables.
from src.models.base import metadata


def upgrade(connection):
    # Version 1 is additive and fully declarative.
    metadata.create_all(connection)
    # Seed the handover shelf lock once so runtime only takes a row lock; an
    # INSERT IGNORE racing another INSERT IGNORE before a FOR UPDATE deadlocks.
    connection.execute(text("INSERT IGNORE INTO sync_locks (lock_key) VALUES ('handover')"))
