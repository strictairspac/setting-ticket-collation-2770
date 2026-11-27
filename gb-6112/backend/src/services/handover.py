from sqlalchemy import and_, select

from src.domain.collation import isolated_tables
from src.domain.repairs import LabelShortage, assign
from src.domain.tickets import ticket_rows
from src.models.handovers import handovers
from src.models.labels import labels
from src.models.reviews import reviews
from src.models.runs import runs
from . import audit, labels as label_service

RESERVED = "reserved"
EXPIRED = "expired"
DISPENSED = "dispensed"


class HandoverError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message
        super().__init__(message)


def _tickets(db, run):
    from src.models.cases import cases

    payload = db.execute(select(cases.c.payload).where(cases.c.id == run["case_id"])).scalar_one()
    return ticket_rows(payload)


def _stock(db, workshops):
    """Lock the available spare labels of the involved workshops, in id order."""
    query = (
        select(labels)
        .where(and_(labels.c.workshop.in_(workshops), labels.c.status == label_service.AVAILABLE))
        .order_by(labels.c.id)
        .with_for_update()
    )
    grouped = {}
    for row in db.execute(query).mappings():
        grouped.setdefault(row["workshop"], []).append(dict(row))
    return grouped


def _manifest(db, run_id):
    ticket = db.execute(select(handovers).where(handovers.c.run_id == run_id)).mappings().first()
    if ticket is None:
        return None
    # Report the snapshot taken at handover time, with the live label status
    # layered on so the page shows what actually happened to each spare.
    live = {
        row["id"]: row for row in db.execute(
            select(labels).where(labels.c.run_id == run_id)
        ).mappings()
    }
    assigned = []
    for entry in ticket["manifest"].get("assigned", []):
        current = live.get(entry["label_id"])
        assigned.append({
            **entry,
            "status": current["status"] if current else "available",
            "expires_at": current["expires_at"] if current else ticket["expires_at"],
        })
    return {
        "run_id": ticket["run_id"], "actor": ticket["actor"], "state": ticket["state"],
        "reserved_at": ticket["reserved_at"], "expires_at": ticket["expires_at"],
        "assigned": assigned,
    }


def current(db, run_id):
    return _manifest(db, run_id)


def view(db, run):
    """Everything the handover page needs for one run."""
    from src.services import reviews

    # Day rollover may have released this run's labels since the last view, so
    # reconcile before reporting the manifest.
    sweep(db, label_service.clock())
    manifest = _manifest(db, run["id"])
    label_ids = [entry["label_id"] for entry in (manifest or {}).get("assigned", [])]
    return {
        "run_id": run["id"],
        "state": db.execute(
            select(handovers.c.state).where(handovers.c.run_id == run["id"])
        ).scalar_one_or_none(),
        "signed": reviews.get(db, run["id"]),
        "manifest": manifest,
        "labels": [
            dict(row) for row in db.execute(
                select(labels).where(labels.c.id.in_(label_ids)).order_by(labels.c.id)
            ).mappings()
        ] if label_ids else [],
    }


def _expire(db, ticket, now):
    """Day rollover: the reservation went back to the shelf, run needs a rewrite."""
    labels_done = db.execute(
        labels.update()
        .where(and_(labels.c.run_id == ticket["run_id"], labels.c.status == label_service.RESERVED))
        .values(status=label_service.AVAILABLE, run_id=None, ticket_id=None,
                reserved_at=None, expires_at=None)
    ).rowcount
    db.execute(handovers.update().where(handovers.c.run_id == ticket["run_id"]).values(state=EXPIRED))
    audit.record(db, "handover_expire", "worker", "run", ticket["run_id"])
    return labels_done


def _serialize(db):
    """Take the shelf lock so concurrent volumes queue instead of deadlocking.

    Every path that reads or moves label state between runs (sweep, handover,
    signature) goes through this one row, so an expiry cannot interleave with a
    signature. The row is seeded by the schema migration.
    """
    from sqlalchemy import text

    held = db.execute(text("SELECT lock_key FROM sync_locks WHERE lock_key = 'handover' FOR UPDATE")).first()
    if held is None:
        db.execute(text("INSERT INTO sync_locks (lock_key) VALUES ('handover')"))


def sweep(db, now):
    """Return every unsigned, out-of-day handover to the shelf."""
    _serialize(db)
    stale = db.execute(
        select(handovers).where(
            and_(handovers.c.state == RESERVED, handovers.c.expires_at <= now)
        )
    ).mappings().all()
    for ticket in stale:
        _expire(db, ticket, now)
    return len(stale)


def run_handover(db, run, actor, now):
    """Assign spare labels to every displaced ticket of a completed run.

    The whole volume is verified against the real target tables before a single
    label is reserved. If any workshop is short, the transaction rolls back and
    no label is occupied.
    """
    result = run.get("result") or {}
    if run["status"] != "done" or not result:
        raise HandoverError(409, "批次执行成功后才能配标")
    if db.execute(select(reviews.c.run_id).where(reviews.c.run_id == run["id"])).scalar_one_or_none():
        raise HandoverError(409, "该批次已经签核，不能重新配标")

    sweep(db, now)
    ticket = db.execute(
        select(handovers).where(handovers.c.run_id == run["id"]).with_for_update()
    ).mappings().first()
    if ticket is not None and ticket["state"] == RESERVED:
        # A live reservation is kept as-is so a retry cannot reshuffle labels.
        return _manifest(db, run["id"])
    if ticket is not None and ticket["state"] == EXPIRED:
        raise HandoverError(409, "原单配标已跨日回库，请重新试写后再配标")
    if ticket is not None:
        db.execute(handovers.delete().where(handovers.c.run_id == run["id"]))

    budget = run["parameter"]
    required = result.get("metrics", {}).get("需改号", 0)
    if required > budget:
        raise HandoverError(409, f"需要改号 {required} 张，超过本次预算 {budget} 张；请调高预算重新试写")

    tickets = _tickets(db, run)
    workshops = sorted({ticket_row.workshop for ticket_row in tickets})
    stock = _stock(db, workshops)
    try:
        with isolated_tables(db) as tables:
            assigned = assign(tables, tickets, stock)
    except LabelShortage as exc:
        raise HandoverError(409, f"备用标不足：{exc.describe()}；本次一张也未占用") from exc

    expires_at = label_service.day_end(now)
    snapshot = {
        "assigned": [
            {"ticket_id": ticket_row.id, "workshop": ticket_row.workshop,
             "label_id": label_id, "code": code}
            for ticket_row, label_id, code in assigned
        ]
    }
    # Claim each verified spare for this run. The labels were locked in _stock,
    # so a rowcount of 0 means the stock changed underneath us and we abort.
    for ticket_row, label_id, code in assigned:
        held = db.execute(
            labels.update()
            .where(and_(labels.c.id == label_id, labels.c.status == label_service.AVAILABLE))
            .values(status=label_service.RESERVED, run_id=run["id"], ticket_id=ticket_row.id,
                    reserved_at=now, expires_at=expires_at)
        )
        if held.rowcount != 1:
            raise HandoverError(409, f"备用标 {code} 已被其他卷占用，请重新配标")
    db.execute(handovers.insert().values(
        run_id=run["id"], actor=actor, state=RESERVED, reserved_at=now, expires_at=expires_at,
        manifest=snapshot,
    ))
    label_codes = {entry["ticket_id"]: entry["code"] for entry in snapshot["assigned"]}

    # Reflect the printed label numbers in the run's business rows so the
    # exported handover sheet is self-contained, and keep the digest in step.
    from src.utils.serial import content_digest

    updated = {
        **result,
        "rows": [
            {**row, "目标票号": label_codes[row["工票 ID"]] if row["工票 ID"] in label_codes else row["目标票号"],
             "动作": "已配标" if row["工票 ID"] in label_codes else row["动作"]}
            for row in result.get("rows", [])
        ],
    }
    db.execute(runs.update().where(runs.c.id == run["id"]).values(
        result=updated, digest=content_digest(updated),
    ))
    audit.record(db, "handover", actor, "run", run["id"])
    return _manifest(db, run["id"])


def dispense(db, run_id, now):
    """A signature claims the run's reserved labels."""
    count = db.execute(
        labels.update()
        .where(and_(labels.c.run_id == run_id, labels.c.status == label_service.RESERVED))
        .values(status=label_service.DISPENSED, dispensed_at=now)
    ).rowcount
    db.execute(
        handovers.update()
        .where(and_(handovers.c.run_id == run_id, handovers.c.state == RESERVED))
        .values(state=DISPENSED)
    )
    return count
