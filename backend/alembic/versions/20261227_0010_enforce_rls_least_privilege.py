"""Enforce row-level security and least-privilege grants for the runtime roles.

Before this revision the RLS policy existed but filtered nothing: the API connected
as the owning superuser, views ran with their owner's rights, and a missing role
setting was treated as ADMIN. Login accounts that inherit these group roles are
created by scripts/provision_db_roles.py so that no password lives in a migration.
"""

from collections.abc import Sequence

from alembic import op


revision: str = "20261227_0010"
down_revision: str | None = "20261206_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


VIEWS = (
    "v_incident_overview",
    "v_active_assignments",
    "v_sla_breach_report",
    "v_analyst_workload",
    "v_sla_policy_history",
    "v_department_risk_summary",
    "v_incident_resolution_metrics",
    "v_asset_risk_profile",
    "v_threat_actor_statistics",
    "v_incident_status_timeline",
    "v_analyst_performance",
)

# Tables the views read. security_invoker views need the caller to hold these grants.
REPORTING_TABLES = (
    "actions",
    "analyst_expertise",
    "analysts",
    "asset_network_addresses",
    "asset_types",
    "assets",
    "assignment_roles",
    "departments",
    "expertise",
    "incident_assets",
    "incident_assignment",
    "incident_status_history",
    "incident_threat_actors",
    "incident_types",
    "incidents",
    "severity",
    "sla_policies",
    "threat_actors",
)

# The SQL console may also inspect the audit ledger and the outbox.
CONSOLE_TABLES = REPORTING_TABLES + ("audit_logs", "audit_checkpoints", "event_outbox")

# Every users column except password_hash.
SAFE_USER_COLUMNS = "user_id, name, email, role, department_id, created_at"

ANALYST_AND_REPORTER_RULES = """
    OR (
        current_setting('app.current_user_role', true) = 'REPORTER'
        AND reported_by = NULLIF(current_setting('app.current_user_id', true), '')::INTEGER
    )
    OR (
        current_setting('app.current_user_role', true) = 'ANALYST'
        AND EXISTS (
            SELECT 1 FROM incident_assignment AS ia
            WHERE ia.incident_id = incidents.incident_id
              AND ia.analyst_id = NULLIF(current_setting('app.current_user_id', true), '')::INTEGER
              AND (ia.ended_at IS NULL OR incidents.status IN ('Resolved', 'Closed'))
        )
    )
"""


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return

    # 1. Runtime role: later migrations added tables and recreated views without grants.
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO cims_app;")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cims_app;")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM cims_app;")
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON alembic_version FROM cims_app;")

    # 2. Read-only roles: table grants, but only the non-secret columns of users.
    op.execute(f"GRANT SELECT ON {', '.join(CONSOLE_TABLES + VIEWS)} TO cims_readonly;")
    op.execute(f"GRANT SELECT ON {', '.join(REPORTING_TABLES + VIEWS)} TO cims_reporting;")
    op.execute("REVOKE ALL ON users FROM cims_readonly, cims_reporting;")
    op.execute(f"GRANT SELECT ({SAFE_USER_COLUMNS}) ON users TO cims_readonly, cims_reporting;")

    # 3. Views must apply the caller's privileges and policies, not their owner's.
    for view in VIEWS:
        op.execute(f"ALTER VIEW {view} SET (security_invoker = true);")

    # 4. Fail closed: with no role set for the transaction, no row matches.
    op.execute("ALTER TABLE incidents ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE incidents FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS p_incidents_rbac ON incidents;")
    op.execute(
        f"""
        CREATE POLICY p_incidents_rbac ON incidents
        USING (
            current_setting('app.current_user_role', true) = 'ADMIN'
            {ANALYST_AND_REPORTER_RULES}
        );
        """
    )
    # The ADMIN-only SQL console and reporting accounts read every incident.
    op.execute("DROP POLICY IF EXISTS p_incidents_read_all ON incidents;")
    op.execute(
        """
        CREATE POLICY p_incidents_read_all ON incidents
        FOR SELECT TO cims_readonly, cims_reporting
        USING (true);
        """
    )


def downgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return

    op.execute("DROP POLICY IF EXISTS p_incidents_read_all ON incidents;")
    op.execute("DROP POLICY IF EXISTS p_incidents_rbac ON incidents;")
    op.execute(
        f"""
        CREATE POLICY p_incidents_rbac ON incidents
        USING (
            COALESCE(current_setting('app.current_user_role', true), 'ADMIN') = 'ADMIN'
            {ANALYST_AND_REPORTER_RULES}
        );
        """
    )
    op.execute("ALTER TABLE incidents NO FORCE ROW LEVEL SECURITY;")
    for view in VIEWS:
        op.execute(f"ALTER VIEW {view} RESET (security_invoker);")
    op.execute(f"REVOKE SELECT ({SAFE_USER_COLUMNS}) ON users FROM cims_readonly, cims_reporting;")
    op.execute(f"REVOKE SELECT ON {', '.join(CONSOLE_TABLES)} FROM cims_readonly;")
    op.execute(f"REVOKE SELECT ON {', '.join(REPORTING_TABLES)} FROM cims_reporting;")
