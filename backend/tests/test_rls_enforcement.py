"""Prove that PostgreSQL itself enforces RLS and grants on the logins the API uses.

Runs against a throwaway database with real migrations, seed data and logins, so
commits behave as they do in production and nothing is left behind.
"""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import mongomock
import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.database.mongodb import get_security_logs_collection
from app.database.postgres import (
    OWNER_RLS_CONTEXT,
    RLS_CONTEXT_KEY,
    get_db,
    get_readonly_db,
    set_rls_context,
)
from app.database.provision import provision_logins
from app.database.seed import DEMO_PASSWORD, seed_relational_data
from app.main import app
from app.models import Incident, IncidentAssignment, IncidentStatus, User
from app.services import outbox_worker
from app.services.isolation_demo import DEMO_LOCK_KEY
from app.services.outbox_service import process_pending_outbox_events
from app.services.permission_service import visible_incidents
from app.services.rate_limiter import reset_rate_limiter


PG_URL = os.environ.get("TEST_POSTGRES_URL")
BACKEND = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")


@pytest.fixture(scope="module")
def pg():
    suffix = uuid4().hex[:8]
    database = f"cims_rls_{suffix}"
    base = make_url(PG_URL)
    owner_url = base.set(database=database)
    app_url = owner_url.set(username=f"cims_rls_app_{suffix}", password=uuid4().hex)
    readonly_url = owner_url.set(username=f"cims_rls_ro_{suffix}", password=uuid4().hex)
    owner_dsn, app_dsn, readonly_dsn = (
        url.render_as_string(hide_password=False) for url in (owner_url, app_url, readonly_url)
    )

    server = create_engine(base, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    engines = []
    try:
        with server.connect() as conn:
            conn.execute(text(f"CREATE DATABASE {database}"))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND,
            env={**os.environ, "DATABASE_URL": owner_dsn},
            check=True,
            capture_output=True,
            timeout=120,
        )
        provision_logins(owner_dsn, app_dsn, readonly_dsn)
        provision_logins(owner_dsn, app_dsn, readonly_dsn)  # must be repeatable

        owner = create_engine(owner_dsn)
        api = create_engine(app_dsn, pool_timeout=5)
        # One pooled connection: every session reuses it, so leaked identity would show.
        single = create_engine(app_dsn, pool_size=1, max_overflow=0, pool_timeout=5)
        readonly = create_engine(readonly_dsn, poolclass=NullPool)
        engines = [owner, api, single, readonly]
        OwnerSession = sessionmaker(
            bind=owner, expire_on_commit=False, info={RLS_CONTEXT_KEY: OWNER_RLS_CONTEXT}
        )
        with OwnerSession() as db:
            seed_relational_data(db)
        yield {
            "owner": OwnerSession,
            "api": sessionmaker(bind=api, autoflush=False, expire_on_commit=False),
            "single": sessionmaker(bind=single, autoflush=False, expire_on_commit=False),
            "readonly": sessionmaker(bind=readonly, autoflush=False),
            "urls": (owner_dsn, app_dsn, readonly_dsn),
        }
    finally:
        for engine in engines:
            engine.dispose()
        with server.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)"))
            for url in (app_url, readonly_url):
                conn.execute(text(f"DROP ROLE IF EXISTS {url.username}"))
        server.dispose()


@pytest.fixture()
def client(pg):
    def session_from(factory):
        def dependency():
            with factory() as db:
                yield db

        return dependency

    collection = mongomock.MongoClient()["cims_test"]["security_logs"]
    reset_rate_limiter()
    app.dependency_overrides[get_db] = session_from(pg["api"])
    app.dependency_overrides[get_readonly_db] = session_from(pg["readonly"])
    app.dependency_overrides[get_security_logs_collection] = lambda: collection
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    reset_rate_limiter()


def login(client, email):
    response = client.post("/auth/login", data={"username": email, "password": DEMO_PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def user_id(pg, email):
    with pg["owner"]() as db:
        return db.scalar(select(User.user_id).where(User.email == email))


def raw_incident_ids(db, source="incidents"):
    return set(db.scalars(text(f"SELECT incident_id FROM {source}")).all())


def run_console(client, headers, query):
    return client.post("/sql-console/query", headers=headers, json={"query": query})


def test_runtime_logins_cannot_bypass_rls(pg):
    for factory in (pg["api"], pg["readonly"]):
        with factory() as db:
            assert db.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).one() == (False, False)


@pytest.mark.parametrize("source", ["incidents", "v_incident_overview", "v_sla_breach_report"])
def test_unfiltered_sql_returns_only_rows_the_user_may_see(pg, source):
    reporter = user_id(pg, "reporter@cims.edu")
    analyst = user_id(pg, "maya.analyst@cims.edu")
    with pg["owner"]() as db:
        everything = set(db.scalars(select(Incident.incident_id)).all())
        reported = set(
            db.scalars(select(Incident.incident_id).where(Incident.reported_by == reporter)).all()
        )
        assigned = set(
            db.scalars(
                select(Incident.incident_id)
                .join(IncidentAssignment)
                .where(
                    IncidentAssignment.analyst_id == analyst,
                    IncidentAssignment.ended_at.is_(None)
                    | Incident.status.in_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED]),
                )
            ).all()
        )
    assert reported and reported < everything
    assert assigned and assigned < everything

    with pg["single"]() as db:
        assert raw_incident_ids(db, source) == set()  # no identity: fail closed
        for role, uid, expected in (
            ("REPORTER", reporter, reported),
            ("ANALYST", analyst, assigned),
            ("ADMIN", 1, everything),
        ):
            set_rls_context(db, role=role, user_id=uid)
            assert raw_incident_ids(db, source) == expected
            db.commit()  # identity is transaction-local and must be restored
            assert raw_incident_ids(db, source) == expected
            db.rollback()
            assert raw_incident_ids(db, source) == expected

    with pg["single"]() as db:  # same pooled connection, new session
        assert raw_incident_ids(db, source) == set()


@pytest.mark.parametrize("email", ["admin@cims.edu", "maya.analyst@cims.edu", "reporter@cims.edu"])
def test_similar_incidents_match_the_row_level_security_policy(client, pg, email):
    headers = login(client, email)
    with pg["api"]() as db:
        user = db.scalar(select(User).where(User.email == email))
        set_rls_context(db, role=user.role.value, user_id=user.user_id)
        allowed = set(raw_incident_ids(db))
    with pg["api"]() as db:
        # As an administrator the policy hides nothing, so only the filter is at work.
        set_rls_context(db, role="ADMIN", user_id=0)
        assert set(db.scalars(select(Incident.incident_id).where(visible_incidents(user)))) == allowed
    assert allowed
    for incident_id in allowed:
        response = client.get(f"/incidents/{incident_id}/similar?limit=20", headers=headers)
        assert response.status_code == 200, response.text
        assert {item["incident_id"] for item in response.json()} <= allowed - {incident_id}


def test_reporter_cannot_write_incidents_as_someone_else(pg):
    reporter = user_id(pg, "reporter@cims.edu")
    with pg["api"]() as db:
        set_rls_context(db, role="REPORTER", user_id=reporter)
        changed = db.execute(
            text("UPDATE incidents SET title = 'hijacked' WHERE reported_by <> :uid"),
            {"uid": reporter},
        )
        assert changed.rowcount == 0
        with pytest.raises(ProgrammingError, match="row-level security"):
            db.execute(
                text(
                    "INSERT INTO incidents (title, description, type_id, severity_id, "
                    "sla_policy_id, reported_by, status) "
                    "SELECT 'Forged', 'Forged report', type_id, severity_id, sla_policy_id, "
                    ":other, 'Open' FROM incidents LIMIT 1"
                ),
                {"other": user_id(pg, "admin@cims.edu")},
            )


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM audit_logs",
        "UPDATE audit_logs SET action_type = 'TAMPERED'",
        "UPDATE alembic_version SET version_num = 'x'",
        "ALTER TABLE incidents DISABLE ROW LEVEL SECURITY",
    ],
)
def test_api_login_lacks_dangerous_privileges(pg, statement):
    with pg["api"]() as db, pytest.raises(ProgrammingError, match="permission denied|must be owner"):
        db.execute(text(statement))


def test_incident_lifecycle_works_through_the_restricted_login(client, pg):
    admin = login(client, "admin@cims.edu")
    analyst = login(client, "maya.analyst@cims.edu")
    reporter = login(client, "reporter@cims.edu")
    other_reporter = login(client, "vikram.reporter@cims.edu")

    created = client.post(
        "/incidents",
        headers=reporter,
        json={
            "title": "RLS lifecycle incident",
            "description": "Created through the restricted database login.",
            "type_id": 1,
            "severity_id": 1,
        },
    )
    assert created.status_code == 201, created.text
    url = f"/incidents/{created.json()['incident_id']}"
    assert client.get(url, headers=reporter).status_code == 200
    assert client.get(url, headers=other_reporter).status_code == 404
    assert client.get(url, headers=analyst).status_code == 404

    assigned = client.post(
        "/assignments",
        headers=admin,
        json={
            "incident_id": created.json()["incident_id"],
            "analyst_id": user_id(pg, "maya.analyst@cims.edu"),
        },
    )
    assert assigned.status_code == 201, assigned.text
    # Resolving also ends the assignment that lets the analyst see the row.
    for status in ("Under Investigation", "In Progress", "Resolved", "Closed"):
        moved = client.patch(url, headers=analyst, json={"status": status})
        assert moved.status_code == 200, moved.text
        assert moved.json()["status"] == status

    verified = client.get("/audit/verify", headers=admin)
    assert verified.status_code == 200, verified.text
    assert verified.json()["integrity_valid"] is True


def test_admin_lab_works_through_the_restricted_login(client):
    admin = login(client, "admin@cims.edu")
    for path in ("overview", "schema", "normalization", "hybrid"):
        response = client.get(f"/db-lab/{path}", headers=admin)
        assert response.status_code == 200, response.text
    for preset in client.get("/db-lab/playground/presets", headers=admin).json():
        response = client.post(
            "/db-lab/playground", headers=admin, json={"preset_id": preset["id"]}
        )
        assert response.status_code == 200, response.text
    for scenario in ("duplicate_pk", "invalid_fk", "check_sla", "not_null", "audit_immutable"):
        response = client.post(
            "/db-lab/simulate/integrity", headers=admin, json={"scenario": scenario}
        )
        assert response.json()["rejected"] is True, response.text


def test_outbox_worker_delivers_through_the_restricted_login(client, pg, monkeypatch):
    admin = login(client, "admin@cims.edu")
    online = app.dependency_overrides[get_security_logs_collection]()

    class Offline:
        def update_one(self, *args, **kwargs):
            raise ServerSelectionTimeoutError("connection refused")

    app.dependency_overrides[get_security_logs_collection] = Offline
    active = next(
        i["incident_id"]
        for i in client.get("/incidents", headers=admin).json()
        if i["status"] not in ("Resolved", "Closed")
    )
    queued = client.post(
        "/security-logs",
        headers=admin,
        json={
            "incident_id": active,
            "source": "Edge Firewall",
            "event_type": "probe",
            "severity": "Low",
            "description": "Queued while MongoDB was offline.",
        },
    )
    assert queued.status_code == 202, queued.text

    # A row another worker is delivering is skipped, not waited for.
    with pg["api"]() as other, pg["api"]() as db:
        other.execute(text("SELECT 1 FROM event_outbox WHERE status = 'PENDING' FOR UPDATE"))
        skipped = process_pending_outbox_events(db, online)
        assert skipped == {"processed": 0, "retried": 0, "failed": 0}

    monkeypatch.setattr(outbox_worker, "SessionLocal", pg["api"])
    monkeypatch.setattr(outbox_worker, "get_security_logs_collection", lambda: online)
    outbox_worker.deliver_waiting_events()
    assert online.count_documents({"log_id": queued.json()["log_id"]}) == 1


def test_isolation_demo_shows_write_skew_only_below_serializable(client, pg):
    admin = login(client, "admin@cims.edu")
    tables = ("incidents", "incident_assignment", "audit_logs")

    def operational_counts():
        with pg["owner"]() as db:
            return [db.scalar(text(f"SELECT count(*) FROM {table}")) for table in tables]

    before = operational_counts()
    for _ in range(3):  # the outcome must not depend on timing or earlier runs
        response = client.post("/db-lab/simulate/isolation", headers=admin)
        assert response.status_code == 200, response.text
        levels = {entry["level"]: entry for entry in response.json()["levels"]}
        for level in ("READ COMMITTED", "REPEATABLE READ"):
            assert levels[level]["on_call_after"] == 0
            assert levels[level]["rule_broken"] is True
            assert levels[level]["serialization_failure"] is False
        assert levels["SERIALIZABLE"]["on_call_after"] == 1
        assert levels["SERIALIZABLE"]["rule_broken"] is False
        assert levels["SERIALIZABLE"]["serialization_failure"] is True
        for level, entry in levels.items():
            # Reported by PostgreSQL itself, so the levels are really in force.
            assert entry["steps"][0]["detail"].endswith(level.lower())
    assert operational_counts() == before
    with pg["owner"]() as db:
        assert db.scalar(text("SELECT count(*) FROM lab.on_call")) == 0

    # Pooled connections go back to the default level.
    for _ in range(5):
        with pg["api"]() as db:
            assert db.scalar(text("SHOW transaction_isolation")) == "read committed"


def test_isolation_demo_refuses_a_second_run_at_the_same_time(client, pg):
    admin = login(client, "admin@cims.edu")
    with pg["owner"]() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": DEMO_LOCK_KEY})
        busy = client.post("/db-lab/simulate/isolation", headers=admin)
        assert busy.status_code == 409, busy.text
    assert client.post("/db-lab/simulate/isolation", headers=admin).status_code == 200


def test_sql_console_reads_operational_data(client, pg):
    admin = login(client, "admin@cims.edu")
    with pg["owner"]() as db:
        total = db.scalar(text("SELECT COUNT(*) FROM incidents"))
    for source in ("incidents", "v_incident_overview", "v_sla_breach_report"):
        response = run_console(client, admin, f"SELECT COUNT(*) FROM {source}")
        assert response.status_code == 200, response.text
        assert response.json()["rows"] == [[total]]
    for query in (
        "SELECT user_id, name, email, role FROM users",
        "SELECT * FROM audit_logs",
        "SELECT * FROM v_active_assignments",
        "SELECT * FROM v_analyst_workload",
    ):
        response = run_console(client, admin, query)
        assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "query",
    [
        "SELECT row_to_json(u) FROM users u",
        "SELECT u::text FROM users u",
        "SELECT * FROM users",
        "SELECT rolpassword FROM pg_authid",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename <> current_user",
        "SELECT sp_assign_incident(1, 2, 1)",
    ],
)
def test_sql_console_escapes_are_refused_by_postgresql(client, query):
    response = run_console(client, login(client, "admin@cims.edu"), query)
    assert response.status_code == 400, response.text
    assert "$argon2" not in response.text
    detail = response.json()["detail"].lower()
    assert "permission denied" in detail or "read-only transaction" in detail


def test_console_locks_do_not_outlive_the_request(client):
    admin = login(client, "admin@cims.edu")
    assert run_console(client, admin, "SELECT pg_advisory_lock(424242)").status_code == 200
    held = run_console(
        client, admin, "SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = 424242"
    )
    assert held.json()["rows"] == [[0]]


def test_provisioning_refuses_unsafe_logins(pg):
    owner, app_url, readonly = pg["urls"]
    with pytest.raises(ValueError, match="separate role"):
        provision_logins(owner, owner, readonly)
    with pytest.raises(ValueError, match="different database logins"):
        provision_logins(owner, app_url, app_url)
