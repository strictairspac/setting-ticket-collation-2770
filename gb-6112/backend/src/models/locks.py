from sqlalchemy import Column, String, Table
from .base import metadata


# A single-row-per-name lock table. Handover allocation locks the "handover"
# row so two volumes racing for the same shelf cannot deadlock on gap locks;
# they queue instead, and the loser sees the winner's reservation as a shortage.
sync_locks = Table(
    "sync_locks", metadata,
    Column("lock_key", String(32), primary_key=True),
)
