from src.database import pool
from src.enums import RunState, Verdict
from src.errors import Problem
from src.models import audit, reviews, runs
from src.services import lineage


def read(run_id):
    with pool.connection() as conn:
        review = reviews.retrieve(conn, run_id)
    if review is None:
        raise Problem(404, "review_missing", "The run has no final review.")
    return review


def decide(run_id, actor_id, data):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id, lock=True)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        existing = reviews.retrieve(conn, run_id)
        if existing is not None:
            if existing["verdict"] == data.verdict and existing["note"] == data.note:
                return existing
            raise Problem(409, "review_finalized", "This run already has a final review.")
        if run["state"] != RunState.SUCCEEDED:
            raise Problem(409, "run_not_complete", "Review requires a successful run.")
        if data.verdict == Verdict.APPROVE and not run["report"]["handoff"]["eligible"]:
            raise Problem(409, "gate_not_met", "The reported value did not meet the handoff rule.")
        # Approval makes the pattern numbers authoritative. Serialise handoffs
        # so a concurrent approval waits and then re-links against this one.
        if data.verdict == Verdict.APPROVE:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lineage.LOCK_KEY,))
            numbers = lineage.handoff(conn, run_id, run["report"])
            audit.record(conn, actor_id, "pattern.handed_off", run_id, {
                "sequence": numbers["sequence"],
                "previous_run_id": str(numbers["previous_run_id"]) if numbers["previous_run_id"] else None,
                "numbers": [item["number"] for item in numbers["plan"]["assignments"]],
            })
        review = reviews.create(conn, run_id, actor_id, data)
        audit.record(conn, actor_id, "review.finalized", run_id, {"verdict": data.verdict.value})
        return review
