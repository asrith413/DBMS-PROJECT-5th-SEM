import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pymongo import ASCENDING, MongoClient, TEXT
from pymongo.errors import WriteError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError


PG_URL = os.environ.get("TEST_POSTGRES_URL")
MONGO_URI = os.environ.get("TEST_MONGODB_URI")


@pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")
def test_postgresql_triggers_views_rls_and_procedures():
    engine = create_engine(PG_URL)

    # 1. Verify required SQL views and functions exist
    with engine.connect() as conn:
        views = set(
            conn.execute(
                text("SELECT table_name FROM information_schema.views WHERE table_schema = 'public'")
            )
            .scalars()
            .all()
        )
        assert {"v_analyst_workload", "v_sla_breach_report", "v_incident_overview"} <= views

    # 2. Seed isolated fixture rows inside an outer transaction that always rolls back
    with engine.connect() as conn:
        outer_tx = conn.begin()
        try:
            suffix = uuid4().hex[:8]
            dept_id = conn.execute(
                text(
                    "INSERT INTO departments (department_name, description) "
                    "VALUES (:name, 'CI department') RETURNING department_id"
                ),
                {"name": f"CI_Dept_{suffix}"},
            ).scalar_one()
            admin_id = conn.execute(
                text(
                    "INSERT INTO users (name, email, password_hash, role, department_id) "
                    "VALUES ('CI Admin', :email, 'hash', 'ADMIN', :did) RETURNING user_id"
                ),
                {"email": f"ci_admin_{suffix}@cims.edu", "did": dept_id},
            ).scalar_one()
            analyst_id = conn.execute(
                text(
                    "INSERT INTO users (name, email, password_hash, role, department_id) "
                    "VALUES ('CI Analyst', :email, 'hash', 'ANALYST', :did) RETURNING user_id"
                ),
                {"email": f"ci_analyst_{suffix}@cims.edu", "did": dept_id},
            ).scalar_one()
            conn.execute(
                text("INSERT INTO analysts (user_id) VALUES (:id)"),
                {"id": analyst_id},
            )
            exp_id = conn.execute(
                text(
                    "INSERT INTO expertise (expertise_name, description) "
                    "VALUES (:name, 'CI expertise') RETURNING expertise_id"
                ),
                {"name": f"CI_Phishing_{suffix}"},
            ).scalar_one()
            conn.execute(
                text("INSERT INTO analyst_expertise (analyst_id, expertise_id) VALUES (:aid, :eid)"),
                {"aid": analyst_id, "eid": exp_id},
            )
            rep_a = conn.execute(
                text(
                    "INSERT INTO users (name, email, password_hash, role, department_id) "
                    "VALUES ('CI Rep A', :email, 'hash', 'REPORTER', :did) RETURNING user_id"
                ),
                {"email": f"ci_rep_a_{suffix}@cims.edu", "did": dept_id},
            ).scalar_one()
            rep_b = conn.execute(
                text(
                    "INSERT INTO users (name, email, password_hash, role, department_id) "
                    "VALUES ('CI Rep B', :email, 'hash', 'REPORTER', :did) RETURNING user_id"
                ),
                {"email": f"ci_rep_b_{suffix}@cims.edu", "did": dept_id},
            ).scalar_one()

            type_id = conn.execute(
                text(
                    "INSERT INTO incident_types (name, description) "
                    "VALUES (:name, 'CI test type') RETURNING type_id"
                ),
                {"name": f"CI_Type_{suffix}"},
            ).scalar_one()
            sev_id = conn.execute(
                text(
                    "INSERT INTO severity (level) "
                    "VALUES (:lvl) RETURNING severity_id"
                ),
                {"lvl": f"CI_Sev_{suffix[:10]}"},
            ).scalar_one()
            sla_policy_id = conn.execute(
                text(
                    "INSERT INTO sla_policies (severity_id, version, response_hours, resolution_hours, created_by) "
                    "VALUES (:sid, 1, 2, 24, :adm) RETURNING policy_id"
                ),
                {"sid": sev_id, "adm": admin_id},
            ).scalar_one()

            inc_a = conn.execute(
                text(
                    "INSERT INTO incidents (title, description, type_id, severity_id, sla_policy_id, reported_by, status) "
                    "VALUES ('CI Incident A', 'Owned by Reporter A', :tid, :sid, :pid, :rep, 'Open') RETURNING incident_id"
                ),
                {"tid": type_id, "sid": sev_id, "pid": sla_policy_id, "rep": rep_a},
            ).scalar_one()
            inc_b = conn.execute(
                text(
                    "INSERT INTO incidents (title, description, type_id, severity_id, sla_policy_id, reported_by, status) "
                    "VALUES ('CI Incident B', 'Owned by Reporter B', :tid, :sid, :pid, :rep, 'Open') RETURNING incident_id"
                ),
                {"tid": type_id, "sid": sev_id, "pid": sla_policy_id, "rep": rep_b},
            ).scalar_one()

            # Assign inc_a to analyst via sp_assign_incident
            conn.execute(
                text("SELECT sp_assign_incident(:inc, :an, :adm, 'Primary Analyst')"),
                {"inc": inc_a, "an": analyst_id, "adm": admin_id},
            )

            # Insert an audit_logs row so immutability trigger fires on real row
            audit_id = conn.execute(
                text(
                    "INSERT INTO audit_logs (incident_id, performed_by, action_type, action_data, hash, prev_hash) "
                    "VALUES (:inc, :adm, 'CI_TEST', '{}'::json, :h, :ph) RETURNING log_id"
                ),
                {"inc": inc_a, "adm": admin_id, "h": uuid4().hex * 2, "ph": uuid4().hex * 2},
            ).scalar_one()

            # A. Audit immutability trigger blocks DELETE & UPDATE on existing row
            sp = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(text("DELETE FROM audit_logs WHERE log_id = :id"), {"id": audit_id})
            sp.rollback()

            sp = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(
                    text("UPDATE audit_logs SET action_type = 'TAMPERED' WHERE log_id = :id"),
                    {"id": audit_id},
                )
            sp.rollback()

            # B. Invalid lifecycle transition rejected by trg_validate_incident_transition
            sp = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.execute(
                    text("UPDATE incidents SET status = 'Resolved' WHERE incident_id = :id"),
                    {"id": inc_b},
                )
            sp.rollback()

            # C. Stored function sp_resolve_incident + workload sync trigger
            sp = conn.begin_nested()
            conn.execute(
                text("UPDATE incidents SET status = 'Under Investigation' WHERE incident_id = :id"),
                {"id": inc_a},
            )
            conn.execute(
                text("UPDATE incidents SET status = 'In Progress' WHERE incident_id = :id"),
                {"id": inc_a},
            )
            conn.execute(
                text("SELECT sp_resolve_incident(:inc, :an, 'Resolved in CI')"),
                {"inc": inc_a, "an": analyst_id},
            )
            workload_after = conn.execute(
                text("SELECT derived_active_workload FROM v_analyst_workload WHERE analyst_id = :id"),
                {"id": analyst_id},
            ).scalar_one()
            assert workload_after == 0
            sp.rollback()

            # D. Meaningful Row-Level Security (RLS) checks under non-owner role cims_app
            sp = conn.begin_nested()
            conn.execute(text("SET LOCAL ROLE cims_app"))
            conn.execute(text("SELECT set_config('app.current_user_role', 'REPORTER', true)"))
            conn.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": str(rep_a)})
            rep_a_count = conn.execute(
                text("SELECT COUNT(*) FROM incidents WHERE incident_id IN (:a, :b)"),
                {"a": inc_a, "b": inc_b},
            ).scalar_one()
            assert rep_a_count == 1

            conn.execute(text("SELECT set_config('app.current_user_role', 'ANALYST', true)"))
            conn.execute(text("SELECT set_config('app.current_user_id', :uid, true)"), {"uid": str(analyst_id)})
            analyst_count = conn.execute(
                text("SELECT COUNT(*) FROM incidents WHERE incident_id IN (:a, :b)"),
                {"a": inc_a, "b": inc_b},
            ).scalar_one()
            assert analyst_count == 1

            conn.execute(text("SELECT set_config('app.current_user_role', 'ADMIN', true)"))
            admin_count = conn.execute(
                text("SELECT COUNT(*) FROM incidents WHERE incident_id IN (:a, :b)"),
                {"a": inc_a, "b": inc_b},
            ).scalar_one()
            assert admin_count == 2
            sp.rollback()
        finally:
            outer_tx.rollback()


@pytest.mark.skipif(not MONGO_URI, reason="TEST_MONGODB_URI not set")
def test_mongodb_live_schema_validation_and_text_index():
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    db_name = f"cims_logs_ci_{uuid4().hex[:8]}"
    db = client[db_name]
    try:
        db.create_collection("security_logs")
        db.command(
            "collMod",
            "security_logs",
            validator={
                "$jsonSchema": {
                    "bsonType": "object",
                    "required": ["log_id", "incident_id", "source", "event_type", "severity", "description", "timestamp"],
                    "properties": {
                        "log_id": {"bsonType": "string"},
                        "incident_id": {"bsonType": ["int", "long"]},
                        "severity": {"enum": ["Low", "Medium", "High", "Critical"]},
                    },
                }
            },
            validationLevel="strict",
        )
        col = db["security_logs"]
        col.create_index([("log_id", ASCENDING)], unique=True)
        col.create_index([("description", TEXT), ("source", TEXT)], name="ix_ci_text")

        col.insert_one({
            "log_id": "ci-mongo-001",
            "incident_id": 1,
            "source": "CrowdStrike EDR",
            "event_type": "malware_detection",
            "severity": "Critical",
            "description": "Ransomware encryption attempt blocked by EDR",
            "timestamp": datetime.now(timezone.utc),
        })
        assert col.count_documents({"$text": {"$search": "ransomware"}}) == 1

        with pytest.raises(WriteError):
            col.insert_one({
                "log_id": "ci-mongo-bad",
                "incident_id": 1,
                "source": "Test",
                "event_type": "test",
                "severity": "INVALID_ENUM",
                "description": "Should fail schema validation",
                "timestamp": datetime.now(timezone.utc),
            })
    finally:
        client.drop_database(db_name)
        client.close()
