from pathlib import Path
import json
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.database.mongodb import get_mongo_client, get_security_logs_collection
from app.database.postgres import SessionLocal, set_rls_context
from app.dependencies import AdminUser, DatabaseSession
from app.models import EventOutbox, Incident
from app.schemas.common import RequestModel
from app.services.isolation_demo import DemoBusy, DemoUnavailable, run_isolation_demo
from app.services.normalization_catalog import build_normalization_lab_payload


router = APIRouter(prefix="/db-lab", tags=["Database Intelligence Lab"])


PLAYGROUND_QUERIES: dict[str, dict[str, str]] = {
    "inner_join_3_tables": {
        "title": "INNER JOIN across Incidents, Types & Severity",
        "concept": "Multi-table Relational JOIN",
        "explanation": "Reconstructs denormalized incident details from 3 normalized tables without storing redundant type/SLA text.",
        "sql": (
            "SELECT i.incident_id, i.title, it.name AS incident_type, s.level AS severity, i.status "
            "FROM incidents i "
            "INNER JOIN incident_types it ON it.type_id = i.type_id "
            "INNER JOIN severity s ON s.severity_id = i.severity_id "
            "ORDER BY i.incident_id LIMIT 25"
        ),
    },
    "left_join_workload": {
        "title": "LEFT JOIN Zero-Assignment Analyst Workload",
        "concept": "Outer Join + FILTER Aggregation (v_analyst_workload)",
        "explanation": "Preserves analysts with zero active assignments by left-joining incident_assignment.",
        "sql": "SELECT analyst_id, analyst_name, expertise, derived_active_workload FROM v_analyst_workload",
    },
    "window_ranking": {
        "title": "Window Functions (RANK, DENSE_RANK, ROW_NUMBER)",
        "concept": "OLAP Windowing & Partitioning",
        "explanation": "Ranks incidents within each severity tier by report timestamp without collapsing rows.",
        "sql": (
            "SELECT i.incident_id, s.level AS severity, i.title, i.reported_date, "
            "ROW_NUMBER() OVER (PARTITION BY s.level ORDER BY i.reported_date DESC) AS seq_in_severity, "
            "DENSE_RANK() OVER (ORDER BY sp.resolution_hours ASC) AS urgency_rank "
            "FROM incidents i JOIN severity s ON s.severity_id = i.severity_id "
            "JOIN sla_policies sp ON sp.policy_id = i.sla_policy_id "
            "ORDER BY urgency_rank, seq_in_severity LIMIT 25"
        ),
    },
    "rollup_cube": {
        "title": "GROUP BY ROLLUP (Severity x Status Subtotals)",
        "concept": "Multidimensional OLAP Aggregation",
        "explanation": "Computes per-cell counts, severity subtotals, and grand total in a single SQL pass.",
        "sql": (
            "SELECT COALESCE(s.level, 'ALL_SEVERITIES') AS severity, "
            "COALESCE(i.status, 'ALL_STATUSES') AS status, "
            "COUNT(*) AS incident_count "
            "FROM incidents i JOIN severity s ON s.severity_id = i.severity_id "
            "GROUP BY ROLLUP (s.level, i.status) "
            "ORDER BY s.level NULLS LAST, i.status NULLS LAST"
        ),
    },
    "cte_not_exists": {
        "title": "CTE + NOT EXISTS (Unassigned Open Incidents)",
        "concept": "Correlated Subquery & Anti-Join",
        "explanation": "Finds active incidents that currently have no active analyst assignment.",
        "sql": (
            "WITH open_cases AS (SELECT incident_id, title, status, reported_date FROM incidents WHERE status NOT IN ('Resolved', 'Closed')) "
            "SELECT o.incident_id, o.title, o.status, o.reported_date "
            "FROM open_cases o "
            "WHERE NOT EXISTS (SELECT 1 FROM incident_assignment ia WHERE ia.incident_id = o.incident_id AND ia.ended_at IS NULL) "
            "ORDER BY o.incident_id LIMIT 25"
        ),
    },
    "recursive_cte": {
        "title": "Recursive CTE (Incident Lifecycle Chain)",
        "concept": "WITH RECURSIVE Hierarchical Traversal",
        "explanation": "Traverses ordered status history transitions step-by-step using a recursive CTE.",
        "sql": (
            "WITH RECURSIVE chain AS ("
            "  SELECT history_id, incident_id, old_status, new_status, 1 AS step "
            "  FROM incident_status_history WHERE old_status IS NULL "
            "  UNION ALL "
            "  SELECT h.history_id, h.incident_id, h.old_status, h.new_status, c.step + 1 "
            "  FROM incident_status_history h "
            "  JOIN chain c ON h.incident_id = c.incident_id AND h.old_status = c.new_status AND h.history_id > c.history_id "
            "  WHERE c.step < 6"
            ") SELECT incident_id, step, old_status, new_status FROM chain ORDER BY incident_id, step LIMIT 30"
        ),
    },
    "set_ops_union": {
        "title": "Set Operations (UNION / INTERSECT / EXCEPT)",
        "concept": "Relational Set Algebra",
        "explanation": "Finds incidents that have BOTH linked assets AND linked threat actors using INTERSECT.",
        "sql": (
            "SELECT incident_id FROM incident_assets "
            "INTERSECT "
            "SELECT incident_id FROM incident_threat_actors "
            "ORDER BY incident_id LIMIT 25"
        ),
    },
}


class PlaygroundRequest(RequestModel):
    preset_id: str = Field(min_length=2, max_length=64)
    include_explain: bool = True


class IntegrityDemoRequest(RequestModel):
    scenario: str = Field(min_length=2, max_length=64)


@router.get("/overview")
def lab_overview(_: AdminUser, db: DatabaseSession) -> dict[str, Any]:
    dialect = db.get_bind().dialect.name
    inspector = inspect(db.get_bind())
    tables = inspector.get_table_names()

    table_counts = {}
    for tbl in tables:
        try:
            table_counts[tbl] = db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0
        except SQLAlchemyError:
            db.rollback()
            table_counts[tbl] = 0

    views = []
    triggers = []
    functions = []
    indexes_count = 0
    fk_count = 0
    db_size_bytes = None

    for tbl in tables:
        indexes_count += len(inspector.get_indexes(tbl))
        fk_count += len(inspector.get_foreign_keys(tbl))

    if dialect == "postgresql":
        views = list(
            db.scalars(
                text("SELECT table_name FROM information_schema.views WHERE table_schema = 'public' ORDER BY table_name")
            ).all()
        )
        triggers = list(
            db.scalars(
                text("SELECT DISTINCT trigger_name FROM information_schema.triggers WHERE trigger_schema = 'public' ORDER BY trigger_name")
            ).all()
        )
        functions = list(
            db.scalars(
                text("SELECT routine_name FROM information_schema.routines WHERE routine_schema = 'public' ORDER BY routine_name")
            ).all()
        )
        db_size_bytes = db.scalar(text("SELECT pg_database_size(current_database())"))

    mongo_status = "unavailable"
    mongo_docs = 0
    mongo_indexes = 0
    try:
        get_mongo_client().admin.command("ping")
        col = get_security_logs_collection()
        mongo_docs = col.count_documents({})
        mongo_indexes = len(list(col.list_indexes()))
        mongo_status = "available"
    except Exception:
        pass

    return {
        "dialect": dialect,
        "tables_count": len(tables),
        "relationships_count": fk_count,
        "total_records": sum(table_counts.values()),
        "indexes_count": indexes_count,
        "views_count": len(views),
        "views": views,
        "triggers_count": len(triggers),
        "triggers": triggers,
        "functions_count": len(functions),
        "functions": functions,
        "db_size_bytes": db_size_bytes,
        "table_counts": table_counts,
        "mongodb": {
            "status": mongo_status,
            "documents": mongo_docs,
            "indexes": mongo_indexes,
        },
    }


@router.get("/schema")
def lab_schema(_: AdminUser, db: DatabaseSession) -> dict[str, Any]:
    inspector = inspect(db.get_bind())
    entities = []
    for table_name in sorted(inspector.get_table_names()):
        pk = set(inspector.get_pk_constraint(table_name).get("constrained_columns") or [])
        fks = inspector.get_foreign_keys(table_name)
        fk_map = {}
        for fk in fks:
            for col, ref_col in zip(fk["constrained_columns"], fk["referred_columns"]):
                fk_map[col] = f"{fk['referred_table']}.{ref_col}"
        columns = [
            {
                "name": col["name"],
                "type": str(col["type"]),
                "nullable": bool(col["nullable"]),
                "is_pk": col["name"] in pk,
                "fk_target": fk_map.get(col["name"]),
            }
            for col in inspector.get_columns(table_name)
        ]
        row_count = db.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar() or 0
        entities.append(
            {
                "table_name": table_name,
                "row_count": row_count,
                "columns": columns,
                "indexes": [idx["name"] for idx in inspector.get_indexes(table_name)],
                "foreign_keys": [
                    {
                        "columns": fk["constrained_columns"],
                        "referred_table": fk["referred_table"],
                        "referred_columns": fk["referred_columns"],
                    }
                    for fk in fks
                ],
            }
        )
    relationships = []
    for ent in entities:
        for fk in ent["foreign_keys"]:
            relationships.append(
                {
                    "from_table": ent["table_name"],
                    "from_columns": fk["columns"],
                    "to_table": fk["referred_table"],
                    "to_columns": fk["referred_columns"],
                    "cardinality": "N:1",
                }
            )
    return {"entities": entities, "relationships": relationships}


@router.get("/normalization")
def lab_normalization(_: AdminUser, db: DatabaseSession) -> dict[str, Any]:
    payload = build_normalization_lab_payload()
    # Live lossless reconstruction validation against current database
    inc_raw = db.execute(text("SELECT COUNT(*) FROM incidents")).scalar() or 0
    inc_joined = (
        db.execute(
            text(
                "SELECT COUNT(*) FROM incidents i "
                "JOIN incident_types it ON it.type_id = i.type_id "
                "JOIN severity s ON s.severity_id = i.severity_id "
                "JOIN sla_policies sp ON sp.policy_id = i.sla_policy_id"
            )
        ).scalar()
        or 0
    )
    asset_raw = db.execute(text("SELECT COUNT(*) FROM assets")).scalar() or 0
    asset_joined = (
        db.execute(
            text(
                "SELECT COUNT(*) FROM assets a "
                "JOIN asset_types aty ON aty.asset_type_id = a.asset_type_id "
                "JOIN departments d ON d.department_id = a.department_id"
            )
        ).scalar()
        or 0
    )
    payload["live_lossless_check"] = {
        "incidents_base_count": inc_raw,
        "incidents_reconstructed_count": inc_joined,
        "incidents_lossless": inc_raw == inc_joined,
        "assets_base_count": asset_raw,
        "assets_reconstructed_count": asset_joined,
        "assets_lossless": asset_raw == asset_joined,
    }
    return payload


@router.get("/playground/presets")
def lab_presets(_: AdminUser) -> list[dict[str, str]]:
    return [{"id": k, **v} for k, v in PLAYGROUND_QUERIES.items()]


@router.post("/playground")
def lab_run_playground(
    payload: PlaygroundRequest, _: AdminUser, db: DatabaseSession
) -> dict[str, Any]:
    preset = PLAYGROUND_QUERIES.get(payload.preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail="Unknown playground preset.")
    dialect = db.get_bind().dialect.name
    started = time.perf_counter()
    explain_lines: list[str] = []
    try:
        db.rollback()
        if dialect == "postgresql":
            db.execute(text("SET LOCAL TRANSACTION READ ONLY"))
            db.execute(text("SET LOCAL statement_timeout = '3000ms'"))
        res = db.execute(text(preset["sql"]))
        columns = list(res.keys())
        rows = [[str(c) if c is not None else None for c in r] for r in res.fetchmany(50)]
        if payload.include_explain and dialect == "postgresql":
            plan_rows = db.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {preset['sql']}")).all()
            explain_lines = [r[0] for r in plan_rows]
    except SQLAlchemyError as err:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(getattr(err, "orig", err))) from None
    finally:
        db.rollback()

    return {
        "preset_id": payload.preset_id,
        "title": preset["title"],
        "concept": preset["concept"],
        "explanation": preset["explanation"],
        "sql": preset["sql"],
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "execution_ms": round((time.perf_counter() - started) * 1000, 2),
        "explain_plan": explain_lines,
    }


@router.post("/simulate/transaction")
def lab_simulate_transaction(_: AdminUser, db: DatabaseSession) -> dict[str, Any]:
    """Isolated ACID + SAVEPOINT + ROLLBACK demonstration."""
    steps = []
    initial_count = db.execute(text("SELECT COUNT(*) FROM incident_types")).scalar() or 0
    steps.append({"step": 1, "sql": "BEGIN;", "detail": f"Initial incident_types count = {initial_count}"})
    try:
        db.execute(
            text(
                "INSERT INTO incident_types (name, description) "
                "VALUES ('__SIM_TEMP_TYPE_1__', 'Temporary transaction demo')"
            )
        )
        after_ins = db.execute(text("SELECT COUNT(*) FROM incident_types")).scalar() or 0
        steps.append({"step": 2, "sql": "INSERT INTO incident_types ...;", "detail": f"Uncommitted count inside tx = {after_ins}"})
        sp = db.begin_nested()
        db.execute(
            text(
                "INSERT INTO incident_types (name, description) "
                "VALUES ('__SIM_TEMP_TYPE_2__', 'After savepoint')"
            )
        )
        after_sp = db.execute(text("SELECT COUNT(*) FROM incident_types")).scalar() or 0
        steps.append({"step": 3, "sql": "SAVEPOINT sp1; INSERT ...;", "detail": f"Count after savepoint insert = {after_sp}"})
        sp.rollback()
        after_sp_rb = db.execute(text("SELECT COUNT(*) FROM incident_types")).scalar() or 0
        steps.append({"step": 4, "sql": "ROLLBACK TO SAVEPOINT sp1;", "detail": f"Count restored to {after_sp_rb}"})
    finally:
        db.rollback()
    final_count = db.execute(text("SELECT COUNT(*) FROM incident_types")).scalar() or 0
    steps.append({"step": 5, "sql": "ROLLBACK;", "detail": f"Final persisted count = {final_count} (atomicity preserved)"})
    return {"steps": steps, "persisted_change": final_count != initial_count}


@router.post("/simulate/concurrency")
def lab_simulate_concurrency(admin: AdminUser) -> dict[str, Any]:
    """Runs two independent sessions to demonstrate PostgreSQL isolation & row locking."""
    s1 = SessionLocal()
    s2 = SessionLocal()
    for session in (s1, s2):
        set_rls_context(session, role=admin.role.value, user_id=admin.user_id)
    timeline = []
    try:
        dialect = s1.get_bind().dialect.name
        row = s1.execute(text("SELECT incident_id, title FROM incidents ORDER BY incident_id LIMIT 1")).first()
        if row is None:
            return {"timeline": [], "note": "No incidents available for simulation."}
        inc_id = row[0]
        timeline.append({"session": "S1", "action": f"BEGIN (READ COMMITTED), SELECT incident_id={inc_id} FOR UPDATE"})
        s1.execute(text("SELECT incident_id FROM incidents WHERE incident_id = :id FOR UPDATE"), {"id": inc_id})
        if dialect == "postgresql":
            s2.execute(text("SET LOCAL lock_timeout = '300ms'"))
        try:
            s2.execute(text("SELECT incident_id FROM incidents WHERE incident_id = :id FOR UPDATE"), {"id": inc_id})
            timeline.append({"session": "S2", "action": "Acquired lock (SQLite non-blocking or unlocked)"})
        except SQLAlchemyError as err:
            s2.rollback()
            timeline.append({
                "session": "S2",
                "action": "Blocked by S1 row lock (lock_timeout 300ms) -> Lost update prevented!",
                "error": str(getattr(err, "orig", err)),
            })
        s1.rollback()
        timeline.append({"session": "S1", "action": "ROLLBACK -> Lock released cleanly"})
    finally:
        s1.rollback()
        s2.rollback()
        s1.close()
        s2.close()
    return {
        "timeline": timeline,
        "isolation_note": "In PostgreSQL, READ UNCOMMITTED behaves as READ COMMITTED; dirty reads are impossible.",
    }


@router.post("/simulate/isolation")
def lab_simulate_isolation(_: AdminUser, db: DatabaseSession) -> dict[str, Any]:
    """Run the same write-skew schedule at each PostgreSQL isolation level."""
    engine = db.get_bind()
    if engine.dialect.name != "postgresql":
        return {"levels": [], "note": "This demonstration needs PostgreSQL."}
    try:
        levels = run_isolation_demo(engine)
    except DemoUnavailable:
        raise HTTPException(
            status_code=503,
            detail="The demo table is missing. Run scripts/init_db.py to apply migrations.",
        ) from None
    except DemoBusy:
        raise HTTPException(
            status_code=409, detail="Another isolation demo is running. Try again."
        ) from None
    return {
        "levels": levels,
        "note": (
            "Only SERIALIZABLE keeps the rule. READ COMMITTED and REPEATABLE READ both allow "
            "write skew, because the sessions update different rows. The application must "
            "retry a transaction that fails with SQLSTATE 40001."
        ),
    }


@router.post("/simulate/integrity")
def lab_simulate_integrity(
    payload: IntegrityDemoRequest, _: AdminUser, db: DatabaseSession
) -> dict[str, Any]:
    scenarios = {
        "duplicate_pk": (
            "INSERT INTO severity (severity_id, level) VALUES (1, 'Dup')",
            "Primary Key Uniqueness",
        ),
        "invalid_fk": (
            "INSERT INTO incidents (title, description, type_id, severity_id, sla_policy_id, reported_by, status) VALUES ('FK test', 'Invalid FK test description', 999999, 1, 1, 1, 'Open')",
            "Foreign Key Referential Integrity",
        ),
        "check_sla": (
            "INSERT INTO sla_policies (severity_id, version, response_hours, resolution_hours) VALUES (1, 999, 20, 5)",
            "CHECK Constraint (resolution_hours >= response_hours)",
        ),
        "not_null": (
            "INSERT INTO incident_types (name, description) VALUES (NULL, 'Missing name')",
            "NOT NULL Domain Constraint",
        ),
        "audit_immutable": (
            "DELETE FROM audit_logs WHERE log_id = (SELECT MIN(log_id) FROM audit_logs)",
            "Least-Privilege REVOKE, backed by trg_audit_logs_immutable",
        ),
    }
    entry = scenarios.get(payload.scenario)
    if not entry:
        raise HTTPException(status_code=404, detail="Unknown integrity scenario.")
    sql_stmt, rule_name = entry
    try:
        db.rollback()
        db.execute(text(sql_stmt))
        db.rollback()
        return {"scenario": payload.scenario, "rule": rule_name, "rejected": False, "error": "Statement succeeded unexpectedly (rolled back)."}
    except (IntegrityError, SQLAlchemyError) as err:
        db.rollback()
        return {
            "scenario": payload.scenario,
            "rule": rule_name,
            "sql": sql_stmt,
            "rejected": True,
            "error": str(getattr(err, "orig", err)),
        }


@router.get("/hybrid")
def lab_hybrid_explorer(_: AdminUser, db: DatabaseSession) -> dict[str, Any]:
    outbox_rows = db.scalars(select(EventOutbox).order_by(EventOutbox.event_id.desc()).limit(25)).all()
    pg_incidents = db.execute(text("SELECT COUNT(*) FROM incidents")).scalar() or 0
    mongo_logs = 0
    mongo_status = "unavailable"
    try:
        col = get_security_logs_collection()
        mongo_logs = col.count_documents({})
        mongo_status = "available"
    except Exception:
        pass
    return {
        "postgresql_incidents": pg_incidents,
        "mongodb_logs": mongo_logs,
        "mongodb_status": mongo_status,
        "outbox_events": [
            {
                "event_id": r.event_id,
                "aggregate_id": r.aggregate_id,
                "event_type": r.event_type,
                "status": r.status,
                "retry_count": r.retry_count,
                "created_at": r.created_at.isoformat(),
                "processed_at": r.processed_at.isoformat() if r.processed_at else None,
            }
            for r in outbox_rows
        ],
    }


@router.get("/backups")
def lab_backups(_: AdminUser) -> dict[str, Any]:
    backup_dir = Path(__file__).resolve().parents[3] / "backups"
    manifests = []
    if backup_dir.exists():
        for manifest_path in sorted(backup_dir.glob("*/manifest.json"), reverse=True)[:10]:
            try:
                manifests.append(json.loads(manifest_path.read_text(encoding="utf-8")))
            except Exception:
                pass
    return {"backup_directory": str(backup_dir), "manifests": manifests}
