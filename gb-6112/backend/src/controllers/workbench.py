from fastapi import HTTPException
from redis.exceptions import RedisError
from src.config.resources import cache, engine
from src.services import cases, handover, labels, runs, reviews


def new_case(data, user):
    with engine.begin() as db:
        return cases.create(db, data, user["username"])


def new_run(case_id, data, user):
    with engine.begin() as db:
        run = runs.enqueue(db, case_id, data.parameter, user["username"])
    try:
        cache.lpush("workbench:wake", str(run["id"]))
        cache.ltrim("workbench:wake", 0, 99)
    except RedisError:
        # The database holds the durable queue. The worker also polls it.
        pass
    return run


def new_review(run_id, data, user):
    with engine.begin() as db:
        return reviews.sign(db, run_id, data, user["username"])


def register_labels(data, user):
    with engine.begin() as db:
        return labels.register(db, data, user["username"])


def assign_labels(run_id, user):
    with engine.begin() as db:
        run = runs.get(db, run_id)
        try:
            return handover.run_handover(db, run, user["username"], labels.clock())
        except handover.HandoverError as exc:
            raise HTTPException(exc.status, exc.message) from exc


def handover_view(run_id):
    with engine.begin() as db:
        run = runs.get(db, run_id)
        handover.sweep(db, labels.clock())
        return handover.view(db, run)
