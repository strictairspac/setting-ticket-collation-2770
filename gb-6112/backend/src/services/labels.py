"""Warehouse spare-label ledger: registration, expiry and dispensing.

Lifecycle: available -> reserved (on a run, pending signature) -> dispensed (on
signature). A reservation never crosses a calendar day: an unsigned reservation
returns to the shelf and the run's result must be written again.
"""
from time import time

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.models.labels import labels
from . import audit

AVAILABLE = "available"
RESERVED = "reserved"
DISPENSED = "dispensed"

DAY_SECONDS = 24 * 60 * 60
BUSINESS_TZ_OFFSET = 8 * 60 * 60


def clock():
    return int(time())


def day_end(moment):
    """Epoch seconds at the next business-day boundary after ``moment``."""
    shifted = moment + BUSINESS_TZ_OFFSET
    return (shifted // DAY_SECONDS + 1) * DAY_SECONDS - BUSINESS_TZ_OFFSET


def list_entries(db):
    query = select(labels).order_by(labels.c.id)
    return [dict(row) for row in db.execute(query).mappings()]


def register(db, data, actor):
    from src.domain.labels import label_rows

    rows = label_rows(data.payload)
    created = []
    now = clock()
    seen = set()
    for row in rows:
        key = (row["workshop"], row["code"])
        if key in seen:
            raise HTTPException(409, f"同一批里工作间 {row['workshop']} 重复登记备用标 {row['code']}")
        seen.add(key)
        try:
            with db.begin_nested():
                result = db.execute(labels.insert().values(
                    workshop=row["workshop"], code=row["code"], status=AVAILABLE,
                    created_by=actor, created_at=now,
                ))
        except IntegrityError as exc:
            if not exc.orig.args or exc.orig.args[0] != 1062:
                raise
            raise HTTPException(409, f"工作间 {row['workshop']} 已有备用标 {row['code']}") from exc
        created.append(result.inserted_primary_key[0])
    audit.record(db, "register_labels", actor, "label", created[-1] if created else 0)
    return [entry for entry in list_entries(db) if entry["id"] in set(created)]
