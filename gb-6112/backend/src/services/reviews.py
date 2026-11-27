from time import time

from fastapi import HTTPException
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from src.constants.job_state import JobState
from src.models.handovers import handovers
from src.models.reviews import reviews
from . import audit, handover, runs


def get(db, run_id):
    row = db.execute(select(reviews).where(reviews.c.run_id == run_id)).mappings().first()
    return dict(row) if row else None


def sign(db, run_id, data, actor):
    run = runs.get(db, run_id)
    if run["status"] != JobState.DONE:
        raise HTTPException(409, "批次执行成功后才能签核")
    # Reconcile expired reservations under the shelf lock before deciding,
    # otherwise a stale row could be dispensed after its day already ended.
    handover.sweep(db, int(time()))
    state = db.execute(
        select(handovers.c.state).where(handovers.c.run_id == run_id).with_for_update()
    ).scalar_one_or_none()
    if state == handover.EXPIRED:
        raise HTTPException(409, "配标已跨日回库，请重新试写并配标后再签署")
    try:
        db.execute(insert(reviews).values(run_id=run_id, note=data.note, actor=actor, created_at=int(time())))
    except IntegrityError as exc:
        raise HTTPException(409, "该批次已经签核") from exc
    # A signature is what lets the tickets claim their held labels. The first
    # successful signature moves reserved -> dispensed; a retried signature is
    # rejected above and must not touch the stock again.
    if state == handover.RESERVED:
        handover.dispense(db, run_id, int(time()))
    audit.record(db, "review", actor, "run", run_id)
    return get(db, run_id)
