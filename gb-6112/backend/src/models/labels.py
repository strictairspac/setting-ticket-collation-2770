from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, Table, UniqueConstraint
from .base import metadata


# Spare labels are pre-printed per workshop. The warehouse keeps the workshop
# apart with the binary collation, but the printed number is compared with the
# target collation, so two labels that would collide after the migration can
# never both be registered for the same workshop.
labels = Table(
    "spare_labels", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workshop", String(32, collation="utf8mb4_0900_bin"), nullable=False),
    Column("code", String(60, collation="utf8mb4_0900_ai_ci"), nullable=False),
    Column("status", String(16), nullable=False, index=True),
    Column("run_id", ForeignKey("runs.id"), nullable=True, index=True),
    Column("ticket_id", String(16), nullable=True),
    Column("reserved_at", BigInteger, nullable=True),
    Column("expires_at", BigInteger, nullable=True),
    Column("dispensed_at", BigInteger, nullable=True),
    Column("created_by", String(48), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    UniqueConstraint("workshop", "code", name="uq_spare_labels_workshop_code"),
    mysql_charset="utf8mb4",
)
