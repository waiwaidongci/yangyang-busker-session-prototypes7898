"""Turn a successful run into a stable, serialized pattern-number handoff.

Handing off a run is the moment its pattern numbers become authoritative, so it
happens inside the approving transaction.  A project-wide advisory lock
serialises handoffs: the first attempt to commit keeps the numbers it issued,
and a concurrent attempt waits for that commit and then recomputes its pairing
against the handoff that won.  A retry of an already-handed-off run replays the
committed plan instead of linking a second time.
"""
from src.domain import lineage
from src.models import lineage as records

LOCK_KEY = 71929


def _incoming(report, anchor_ids):
    prototypes = {prototype["session_pattern"]: prototype for prototype in report["diagnostics"]["prototypes"]}
    records = report["artifact"]["records"]
    return lineage.cards_by_pattern(records, prototypes, anchor_ids)


def handoff(conn, run_id, report):
    """Resolve the committed pattern-number plan for a run inside ``conn``.

    ``conn`` must be an open transaction that already holds the handoff lock.
    Only the retrained run's holdout cards anchor the alignment; the snapshot
    keeps every card so a later retrain can match against it.
    """
    existing = records.for_run(conn, run_id)
    if existing is not None:
        return existing

    anchors = _incoming(report, report["diagnostics"].get("holdout_ids"))
    complete = _incoming(report, None)
    current = records.current(conn)
    plan = lineage.align(
        current["snapshot"] if current else {},
        anchors,
        records.used_numbers(conn),
    )
    snapshot = lineage.snapshot(complete, plan["assignments"])
    committed, created = records.commit(
        conn, run_id, current["run_id"] if current else None, plan, snapshot,
    )
    if created:
        records.claim(conn, [item["number"] for item in plan["assignments"]], run_id)
        records.retire(conn, plan["retired_numbers"])
    return committed


def read(conn, run_id):
    """Read a committed handoff without creating one."""
    return records.for_run(conn, run_id)
