from datetime import datetime, timedelta, timezone
import os


os.environ.setdefault(
    "JWT_SECRET_KEY",
    "x7G!2pQ#9Lm$4Vz@8Nc%6Tk&3Hs*5Wr!1Yb#7Df@2Kq",
)

# The background worker would open the real databases from .env.
os.environ["OUTBOX_POLL_SECONDS"] = "0"

import mongomock
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.mongodb import get_security_logs_collection
from app.database.postgres import get_db, get_readonly_db
from app.main import app
from app.models import (
    Analyst,
    Asset,
    AssetNetworkAddress,
    Incident,
    IncidentStatus,
    IncidentType,
    Role,
    Severity,
    SlaPolicy,
    User,
)
from app.models.base import Base
from app.services.audit_service import create_audit_log
from app.services.auth_service import clear_revoked_tokens, hash_password
from app.services.normalization_service import (
    resolve_asset_type_id,
    resolve_department_id,
    sync_analyst_expertise,
)
from app.services.rate_limiter import reset_rate_limiter


TEST_PASSWORD = "TestPassword123!"


@pytest.fixture()
def context():
    reset_rate_limiter()
    clear_revoked_tokens()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    db = TestingSession()

    sec_dept = resolve_department_id(db, department_name="Security")
    soc_dept = resolve_department_id(db, department_name="SOC")
    fin_dept = resolve_department_id(db, department_name="Finance")
    admin = User(
        name="Test Admin",
        email="admin@cims.edu",
        password_hash=hash_password(TEST_PASSWORD),
        role=Role.ADMIN,
        department_id=sec_dept,
    )
    analyst_user = User(
        name="Test Analyst",
        email="analyst@cims.edu",
        password_hash=hash_password(TEST_PASSWORD),
        role=Role.ANALYST,
        department_id=soc_dept,
    )
    reporter = User(
        name="Test Reporter",
        email="reporter@cims.edu",
        password_hash=hash_password(TEST_PASSWORD),
        role=Role.REPORTER,
        department_id=fin_dept,
    )
    db.add_all([admin, analyst_user, reporter])
    db.flush()
    analyst = Analyst(user_id=analyst_user.user_id)
    incident_type = IncidentType(name="Phishing", description="Credential theft attempts")
    medium = Severity(level="Medium")
    critical = Severity(level="Critical")
    asset = Asset(
        name="Finance Laptop",
        asset_type_id=resolve_asset_type_id(db, type_name="Employee Laptop"),
        department_id=fin_dept,
    )
    db.add_all([analyst, incident_type, medium, critical, asset])
    db.flush()
    sync_analyst_expertise(db, analyst_id=analyst.user_id, expertise_text="Identity security")
    db.add(
        AssetNetworkAddress(
            asset_id=asset.asset_id,
            ip_address="10.1.1.25",
            interface_name="eth0",
            is_primary=True,
        )
    )
    med_policy = SlaPolicy(
        severity_id=medium.severity_id,
        version=1,
        response_hours=8,
        resolution_hours=72,
    )
    crit_policy = SlaPolicy(
        severity_id=critical.severity_id,
        version=1,
        response_hours=1,
        resolution_hours=8,
    )
    db.add_all([med_policy, crit_policy])
    db.flush()
    incident = Incident(
        title="Baseline phishing report",
        description="A finance user received a credential harvesting message.",
        type_id=incident_type.type_id,
        severity_id=medium.severity_id,
        sla_policy_id=med_policy.policy_id,
        reported_by=reporter.user_id,
        status=IncidentStatus.OPEN,
        reported_date=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    db.add(incident)
    db.flush()
    create_audit_log(
        db,
        incident_id=incident.incident_id,
        performed_by=reporter.user_id,
        action_type="INCIDENT_CREATED",
        action_data={"title": incident.title, "status": IncidentStatus.OPEN.value},
        timestamp=incident.reported_date,
    )
    db.commit()

    mongo_client = mongomock.MongoClient()
    collection = mongo_client["cims_test"]["security_logs"]

    def override_db():
        yield db

    def override_collection():
        return collection

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_readonly_db] = override_db
    app.dependency_overrides[get_security_logs_collection] = override_collection

    with TestClient(app) as client:
        yield {
            "client": client,
            "db": db,
            "engine": engine,
            "collection": collection,
            "admin": admin,
            "analyst": analyst,
            "analyst_user": analyst_user,
            "reporter": reporter,
            "incident_type": incident_type,
            "medium": medium,
            "critical": critical,
            "asset": asset,
            "incident": incident,
        }

    app.dependency_overrides.clear()
    reset_rate_limiter()
    clear_revoked_tokens()
    db.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


def login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        "/auth/login", data={"username": email, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def admin_headers(context):
    return login(context["client"], context["admin"].email)


@pytest.fixture()
def analyst_headers(context):
    return login(context["client"], context["analyst_user"].email)


@pytest.fixture()
def reporter_headers(context):
    return login(context["client"], context["reporter"].email)
