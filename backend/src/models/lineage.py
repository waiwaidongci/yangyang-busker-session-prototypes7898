"""Stable pattern numbers carried across retrained observation versions."""
from psycopg.types.json import Jsonb


SUMMARY = "run_id, sequence, previous_run_id, plan"
SNAPSHOT = f"{SUMMARY}, snapshot"


def current(conn):
    """The latest committed pattern handoff, or ``None`` before the first one."""
    return conn.execute(f"SELECT {SNAPSHOT} FROM pattern_handoffs ORDER BY sequence DESC LIMIT 1").fetchone()


def for_run(conn, run_id):
    return conn.execute(f"SELECT {SNAPSHOT} FROM pattern_handoffs WHERE run_id=%s", (run_id,)).fetchone()


def used_numbers(conn):
    return [row["number"] for row in conn.execute("SELECT number FROM pattern_numbers ORDER BY number")]


def claim(conn, numbers, run_id):
    """Insert newly issued numbers. Numbers already issued are never reused."""
    for number in numbers:
        conn.execute(
            """INSERT INTO pattern_numbers(number, status, run_id) VALUES (%s, 'in_use', %s)
            ON CONFLICT (number) DO NOTHING""", (number, run_id),
        )


def retire(conn, numbers):
    for number in numbers:
        conn.execute("UPDATE pattern_numbers SET status='retired' WHERE number=%s", (number,))


def commit(conn, run_id, previous_run_id, plan, snapshot):
    created = conn.execute(
        f"""INSERT INTO pattern_handoffs(run_id, previous_run_id, plan, snapshot)
        VALUES (%s,%s,%s,%s) ON CONFLICT(run_id) DO NOTHING RETURNING {SUMMARY}""",
        (run_id, previous_run_id, Jsonb(plan), Jsonb(snapshot)),
    ).fetchone()
    if created:
        return created, True
    return for_run(conn, run_id), False
