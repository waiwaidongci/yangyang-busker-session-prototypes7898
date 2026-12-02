import csv
import io

from src.database import pool
from src.domain import handoff
from src.domain.contract import RESOURCE
from src.enums import Verdict
from src.errors import Problem
from src.models import reviews, runs
from src.services import lineage


def publication(run_id):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        review = reviews.retrieve(conn, run_id)
        numbers = lineage.read(conn, run_id) if review is not None and review["verdict"] == Verdict.APPROVE else None
    if review is None or review["verdict"] != Verdict.APPROVE:
        raise Problem(409, "release_not_approved", "Publication requires reviewer approval.")
    return {
        "release_id": run_id,
        "resource": RESOURCE,
        "dataset_id": run["dataset_id"],
        "dataset_sha256": run["report"]["dataset_sha256"],
        "handoff": run["report"]["handoff"],
        "artifact": run["report"]["artifact"],
        "pattern_numbers": numbers["plan"] if numbers else None,
        "review": review,
    }


def render_csv(release):
    artifact = release["artifact"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=artifact["columns"])
    writer.writeheader()
    for row in artifact["records"]:
        # Untrusted sample IDs and categories must not become spreadsheet formulas.
        safe = {
            key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
            for key, value in row.items()
        }
        writer.writerow(safe)
    return buffer.getvalue()


def pattern_numbers(run_id):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        review = reviews.retrieve(conn, run_id)
        numbers = lineage.read(conn, run_id) if review is not None and review["verdict"] == Verdict.APPROVE else None
    if review is None or review["verdict"] != Verdict.APPROVE:
        raise Problem(409, "release_not_approved", "Publication requires reviewer approval.")
    if numbers is None:
        raise Problem(409, "pattern_numbers_missing", "No pattern numbers were handed off for this run.")
    plan = numbers["plan"]
    return {
        "release_id": run_id,
        "dataset_sha256": run["report"]["dataset_sha256"],
        "handoff_run_id": numbers["run_id"],
        "handoff_sequence": numbers["sequence"],
        "previous_run_id": numbers["previous_run_id"],
        "assignments": plan["assignments"],
        "retired_numbers": plan["retired_numbers"],
        "used_numbers": plan["used_numbers"],
    }


def allocation(run_id, capacity):
    released = publication(run_id)
    plan = handoff.plan(released["artifact"]["records"], capacity)
    return {
        **plan,
        "capacity": capacity,
        "release_id": released["release_id"],
        "dataset_sha256": released["dataset_sha256"],
        "action": released["handoff"]["action"],
        "pattern_numbers": [
            {key: item[key] for key in (
                "session_pattern", "number", "status", "previous_number",
                "previous_session_pattern", "shared_card_count",
            )}
            for item in (released["pattern_numbers"]["assignments"]
                         if released["pattern_numbers"] else [])
        ],
    }
