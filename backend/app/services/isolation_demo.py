"""Write-skew demonstration: one schedule, run at each PostgreSQL isolation level.

Rule: at least one analyst must stay on call. Two sessions each see two analysts on
call, so each lets a different analyst sign off. They update different rows, so row
locks never make them wait for each other.
"""

from typing import Any

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError


ISOLATION_LEVELS = ("READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE")
SERIALIZATION_FAILURE = "40001"
DEMO_LOCK_KEY = 0x43494D534C4142  # "CIMSLAB"

COUNT_SQL = "SELECT count(*) FROM lab.on_call WHERE on_call"
SIGN_OFF_SQL = "UPDATE lab.on_call SET on_call = false WHERE analyst = '{}'"


class DemoUnavailable(Exception):
    """The scratch table is missing because migrations have not been applied."""


class DemoBusy(Exception):
    """Another run is using the scratch table."""


def _count_on_call(connection: Connection) -> int:
    return connection.execute(text(COUNT_SQL)).scalar_one()


def _run_level(engine: Engine, control: Connection, level: str) -> dict[str, Any]:
    control.execute(text("DELETE FROM lab.on_call"))
    control.execute(text("INSERT INTO lab.on_call VALUES ('Maya', true), ('Noah', true)"))
    steps: list[dict[str, Any]] = []

    def record(session: str, sql: str, detail: str, error: str | None = None) -> None:
        steps.append({"session": session, "sql": sql, "detail": detail, "error": error})

    failed = False
    with (
        engine.connect().execution_options(isolation_level=level) as s1,
        engine.connect().execution_options(isolation_level=level) as s2,
    ):
        for name, session in (("S1", s1), ("S2", s2)):
            actual = session.execute(text("SHOW transaction_isolation")).scalar_one()
            record(name, f"BEGIN ISOLATION LEVEL {level}", f"PostgreSQL reports: {actual}")
        for name, session, analyst in (("S1", s1, "Maya"), ("S2", s2, "Noah")):
            seen = _count_on_call(session)
            record(name, COUNT_SQL, f"Sees {seen} on call, so {analyst} may sign off")
        try:
            for name, session, analyst in (("S1", s1, "Maya"), ("S2", s2, "Noah")):
                sql = SIGN_OFF_SQL.format(analyst)
                session.execute(text(sql))
                record(name, sql, f"{analyst} signs off (not committed yet)")
            s1.commit()
            record("S1", "COMMIT", "Committed")
            s2.commit()
            record("S2", "COMMIT", "Committed")
        except DBAPIError as err:
            if getattr(err.orig, "sqlstate", None) != SERIALIZATION_FAILURE:
                raise
            s2.rollback()
            failed = True
            record(
                "S2",
                "COMMIT",
                "PostgreSQL refuses and rolls S2 back",
                str(err.orig).splitlines()[0],
            )
        if failed:
            seen = _count_on_call(s2)
            s2.rollback()
            record("S2", f"Retry: {COUNT_SQL}", f"Now sees {seen} on call, so Noah must stay")

    remaining = _count_on_call(control)
    return {
        "level": level,
        "steps": steps,
        "on_call_after": remaining,
        "rule_broken": remaining == 0,
        "serialization_failure": failed,
    }


def run_isolation_demo(engine: Engine) -> list[dict[str, Any]]:
    # Autocommit keeps the control session out of the demonstrated schedules, and one
    # connection for the whole run holds the lock that keeps two runs apart.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as control:
        if control.execute(text("SELECT to_regclass('lab.on_call')")).scalar() is None:
            raise DemoUnavailable
        lock = {"key": DEMO_LOCK_KEY}
        if not control.execute(text("SELECT pg_try_advisory_lock(:key)"), lock).scalar():
            raise DemoBusy
        try:
            return [_run_level(engine, control, level) for level in ISOLATION_LEVELS]
        finally:
            control.execute(text("DELETE FROM lab.on_call"))
            control.execute(text("SELECT pg_advisory_unlock(:key)"), lock)
