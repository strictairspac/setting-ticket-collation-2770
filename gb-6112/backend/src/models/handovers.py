from sqlalchemy import JSON, BigInteger, Column, ForeignKey, String, Table
from .base import metadata


# One handover per run. The state tells whether the run's spare labels are
# still held (reserved), were returned to the shelf (expired) or were claimed
# by a signature (dispensed). The manifest snapshot survives expiry, when the
# label rows themselves are released back to the shelf.
handovers = Table(
    "handovers", metadata,
    Column("run_id", ForeignKey("runs.id"), primary_key=True),
    Column("actor", String(48), nullable=False),
    Column("state", String(16), nullable=False),
    Column("reserved_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("manifest", JSON, nullable=False),
)
