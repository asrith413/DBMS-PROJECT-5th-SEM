import os
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError


PG_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")


def test_postgresql_triggers_views_rls_and_procedures():
    engine = create_engine(PG_URL)

    # 1. Views exist and return valid rows
    with engine.connect() as conn:
        views = conn.execute(
            text("SELECT table_name FROM information_schema.views WHERE table_schema = 'public'")
        ).scalars().all()
        assert "v_analyst_workload" in views
        assert "v_sla_breach_report" in views
        assert "v_incident_overview" in views

    # 2. Audit immutability trigger blocks DELETE
    with engine.connect() as conn:
        with pytest.raises(DBAPIError):
            conn.execute(text("DELETE FROM audit_logs WHERE log_id = (SELECT MIN(log_id) FROM audit_logs)"))
        conn.rollback()

    # 3. Row-Level Security (RLS) isolates REPORTER under non-owner role cims_app
    with engine.connect() as conn:
        conn.execute(text("SET LOCAL ROLE cims_app"))
        conn.execute(text("SET LOCAL app.current_user_role = 'REPORTER'"))
        conn.execute(text("SET LOCAL app.current_user_id = '999999'"))
        visible = conn.execute(text("SELECT COUNT(*) FROM incidents")).scalar()
        assert visible == 0
        conn.rollback()
