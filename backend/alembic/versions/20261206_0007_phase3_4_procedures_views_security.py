"""Phase 3 & 4: Stored operations, advanced SQL views, PostgreSQL RBAC/RLS, and audit checkpoints."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20261206_0007"
down_revision: str | None = "20261206_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("archived_by", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_incidents_archived_by", "users", ["archived_by"], ["user_id"], ondelete="RESTRICT"
        )
    op.create_index("ix_incidents_archived_by", "incidents", ["archived_by"])

    op.create_table(
        "audit_checkpoints",
        sa.Column("checkpoint_id", sa.Integer(), primary_key=True),
        sa.Column(
            "last_log_id",
            sa.Integer(),
            sa.ForeignKey("audit_logs.log_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("records_count", sa.Integer(), nullable=False),
        sa.Column("chain_head_hash", sa.String(64), nullable=False),
        sa.Column("checkpoint_signature", sa.String(64), nullable=False),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.user_id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_audit_checkpoints_last_log_id", "audit_checkpoints", ["last_log_id"])
    op.create_index("ix_audit_checkpoints_created_by", "audit_checkpoints", ["created_by"])

    if op.get_bind().dialect.name != "postgresql":
        return

    # 1. Stored transactional operations (participate in caller transaction)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_assign_incident(
            p_incident_id INTEGER,
            p_analyst_id INTEGER,
            p_assigned_by INTEGER,
            p_role VARCHAR DEFAULT 'Primary Analyst'
        )
        RETURNS INTEGER AS $$
        DECLARE
            v_status VARCHAR;
            v_assignment_id INTEGER;
        BEGIN
            SELECT status INTO v_status FROM incidents WHERE incident_id = p_incident_id FOR UPDATE;
            IF v_status IS NULL THEN
                RAISE EXCEPTION 'Incident % not found', p_incident_id;
            END IF;
            IF v_status IN ('Resolved', 'Closed') THEN
                RAISE EXCEPTION 'Cannot assign resolved or closed incident %', p_incident_id;
            END IF;

            PERFORM 1 FROM analysts WHERE user_id = p_analyst_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Analyst % not found', p_analyst_id;
            END IF;

            INSERT INTO incident_assignment (incident_id, analyst_id, role)
            VALUES (p_incident_id, p_analyst_id, COALESCE(NULLIF(TRIM(p_role), ''), 'Primary Analyst'))
            RETURNING assignment_id INTO v_assignment_id;

            IF v_status = 'Open' THEN
                UPDATE incidents SET status = 'Assigned' WHERE incident_id = p_incident_id;
                INSERT INTO incident_status_history (incident_id, old_status, new_status, changed_by, reason)
                VALUES (p_incident_id, 'Open', 'Assigned', p_assigned_by, 'Assigned via sp_assign_incident');
            END IF;

            RETURN v_assignment_id;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_reassign_incident(
            p_assignment_id INTEGER,
            p_new_analyst_id INTEGER,
            p_performed_by INTEGER,
            p_role VARCHAR DEFAULT NULL
        )
        RETURNS INTEGER AS $$
        DECLARE
            v_prev incident_assignment%ROWTYPE;
            v_new_assignment_id INTEGER;
        BEGIN
            SELECT * INTO v_prev FROM incident_assignment WHERE assignment_id = p_assignment_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Assignment % not found', p_assignment_id;
            END IF;
            IF v_prev.ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'Assignment % has already ended', p_assignment_id;
            END IF;

            UPDATE incident_assignment
            SET ended_at = CURRENT_TIMESTAMP, ended_by = p_performed_by
            WHERE assignment_id = p_assignment_id;

            INSERT INTO incident_assignment (incident_id, analyst_id, role)
            VALUES (v_prev.incident_id, p_new_analyst_id, COALESCE(NULLIF(TRIM(p_role), ''), v_prev.role))
            RETURNING assignment_id INTO v_new_assignment_id;

            RETURN v_new_assignment_id;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_unassign_incident(
            p_assignment_id INTEGER,
            p_performed_by INTEGER
        )
        RETURNS BOOLEAN AS $$
        DECLARE
            v_ended_at TIMESTAMPTZ;
        BEGIN
            SELECT ended_at INTO v_ended_at FROM incident_assignment WHERE assignment_id = p_assignment_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Assignment % not found', p_assignment_id;
            END IF;
            IF v_ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'Assignment % has already ended', p_assignment_id;
            END IF;

            UPDATE incident_assignment
            SET ended_at = CURRENT_TIMESTAMP, ended_by = p_performed_by
            WHERE assignment_id = p_assignment_id;

            RETURN TRUE;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_resolve_incident(
            p_incident_id INTEGER,
            p_performed_by INTEGER,
            p_reason TEXT DEFAULT 'Resolved via sp_resolve_incident'
        )
        RETURNS TIMESTAMPTZ AS $$
        DECLARE
            v_old_status VARCHAR;
            v_resolved_at TIMESTAMPTZ := CURRENT_TIMESTAMP;
        BEGIN
            SELECT status INTO v_old_status FROM incidents WHERE incident_id = p_incident_id FOR UPDATE;
            IF v_old_status IS NULL THEN
                RAISE EXCEPTION 'Incident % not found', p_incident_id;
            END IF;

            UPDATE incidents
            SET status = 'Resolved', resolved_date = v_resolved_at
            WHERE incident_id = p_incident_id;

            UPDATE incident_assignment
            SET ended_at = v_resolved_at, ended_by = p_performed_by
            WHERE incident_id = p_incident_id AND ended_at IS NULL;

            INSERT INTO incident_status_history (incident_id, old_status, new_status, changed_by, reason, changed_at)
            VALUES (p_incident_id, v_old_status, 'Resolved', p_performed_by, p_reason, v_resolved_at);

            RETURN v_resolved_at;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_escalate_incident(
            p_incident_id INTEGER,
            p_new_severity_id INTEGER,
            p_performed_by INTEGER
        )
        RETURNS BOOLEAN AS $$
        DECLARE
            v_status VARCHAR;
            v_policy_id INTEGER;
        BEGIN
            SELECT status INTO v_status FROM incidents WHERE incident_id = p_incident_id FOR UPDATE;
            IF v_status IS NULL THEN
                RAISE EXCEPTION 'Incident % not found', p_incident_id;
            END IF;
            IF v_status IN ('Resolved', 'Closed') THEN
                RAISE EXCEPTION 'Cannot escalate resolved or closed incident %', p_incident_id;
            END IF;

            SELECT policy_id INTO v_policy_id
            FROM sla_policies
            WHERE severity_id = p_new_severity_id AND effective_until IS NULL
            ORDER BY version DESC
            LIMIT 1;

            UPDATE incidents
            SET severity_id = p_new_severity_id,
                sla_policy_id = COALESCE(v_policy_id, sla_policy_id)
            WHERE incident_id = p_incident_id;

            INSERT INTO actions (incident_id, performed_by, description)
            VALUES (p_incident_id, p_performed_by, 'Severity escalated via sp_escalate_incident');

            RETURN TRUE;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_archive_incident(
            p_incident_id INTEGER,
            p_performed_by INTEGER
        )
        RETURNS TIMESTAMPTZ AS $$
        DECLARE
            v_status VARCHAR;
            v_archived_at TIMESTAMPTZ := CURRENT_TIMESTAMP;
        BEGIN
            SELECT status INTO v_status FROM incidents WHERE incident_id = p_incident_id FOR UPDATE;
            IF v_status IS NULL THEN
                RAISE EXCEPTION 'Incident % not found', p_incident_id;
            END IF;
            IF v_status <> 'Closed' THEN
                RAISE EXCEPTION 'Only Closed incidents may be archived (current status: %)', v_status;
            END IF;

            UPDATE incidents
            SET archived_at = v_archived_at, archived_by = p_performed_by
            WHERE incident_id = p_incident_id;

            RETURN v_archived_at;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    # 2. Advanced SQL Views
    op.execute(
        """
        CREATE OR REPLACE VIEW v_department_risk_summary AS
        SELECT
            COALESCE(d.department_name, u.department, 'Unassigned') AS department_name,
            COUNT(DISTINCT i.incident_id) AS total_incidents,
            COUNT(DISTINCT i.incident_id) FILTER (WHERE s.level = 'Critical') AS critical_incidents,
            COUNT(DISTINCT i.incident_id) FILTER (WHERE i.status NOT IN ('Resolved', 'Closed')) AS active_incidents,
            COUNT(DISTINCT a.asset_id) AS department_assets
        FROM users AS u
        LEFT JOIN departments AS d ON d.department_id = u.department_id
        LEFT JOIN incidents AS i ON i.reported_by = u.user_id
        LEFT JOIN severity AS s ON s.severity_id = i.severity_id
        LEFT JOIN assets AS a ON a.department = COALESCE(d.department_name, u.department)
        GROUP BY COALESCE(d.department_name, u.department, 'Unassigned')
        ORDER BY critical_incidents DESC, total_incidents DESC;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_incident_resolution_metrics AS
        SELECT
            s.level AS severity_level,
            COUNT(i.incident_id) AS total_cases,
            COUNT(i.incident_id) FILTER (WHERE i.resolved_date IS NOT NULL) AS resolved_cases,
            ROUND(AVG(EXTRACT(EPOCH FROM (i.resolved_date - i.reported_date)) / 3600.0)::numeric, 2) AS avg_resolution_hours,
            ROUND(AVG(EXTRACT(EPOCH FROM (i.first_response_at - i.reported_date)) / 3600.0)::numeric, 2) AS avg_first_response_hours
        FROM severity AS s
        LEFT JOIN incidents AS i ON i.severity_id = s.severity_id
        GROUP BY s.severity_id, s.level, s.resolution_sla_hours
        ORDER BY s.resolution_sla_hours ASC;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_asset_risk_profile AS
        SELECT
            a.asset_id,
            a.name AS asset_name,
            a.type AS asset_type,
            a.ip_address,
            a.department,
            COUNT(DISTINCT ia.incident_id) AS linked_incidents,
            COUNT(DISTINCT ia.incident_id) FILTER (WHERE s.level IN ('High', 'Critical')) AS high_critical_incidents
        FROM assets AS a
        LEFT JOIN incident_assets AS ia ON ia.asset_id = a.asset_id
        LEFT JOIN incidents AS i ON i.incident_id = ia.incident_id
        LEFT JOIN severity AS s ON s.severity_id = i.severity_id
        GROUP BY a.asset_id, a.name, a.type, a.ip_address, a.department
        ORDER BY high_critical_incidents DESC, linked_incidents DESC, a.asset_id;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_threat_actor_statistics AS
        SELECT
            ta.actor_id,
            ta.alias,
            COUNT(DISTINCT ita.incident_id) AS attributed_incidents,
            COUNT(DISTINCT ita.incident_id) FILTER (WHERE i.status NOT IN ('Resolved', 'Closed')) AS active_attributed_incidents
        FROM threat_actors AS ta
        LEFT JOIN incident_threat_actors AS ita ON ita.actor_id = ta.actor_id
        LEFT JOIN incidents AS i ON i.incident_id = ita.incident_id
        GROUP BY ta.actor_id, ta.alias
        ORDER BY attributed_incidents DESC, ta.actor_id;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_incident_status_timeline AS
        SELECT
            h.history_id,
            h.incident_id,
            i.title AS incident_title,
            h.old_status,
            h.new_status,
            u.name AS changed_by_name,
            h.reason,
            h.changed_at
        FROM incident_status_history AS h
        JOIN incidents AS i ON i.incident_id = h.incident_id
        JOIN users AS u ON u.user_id = h.changed_by
        ORDER BY h.incident_id, h.changed_at, h.history_id;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_analyst_performance AS
        SELECT
            a.user_id AS analyst_id,
            u.name AS analyst_name,
            a.expertise,
            COUNT(DISTINCT ia.assignment_id) AS total_assignments,
            COUNT(DISTINCT ia.assignment_id) FILTER (WHERE ia.ended_at IS NULL AND i.status NOT IN ('Resolved', 'Closed')) AS active_assignments,
            COUNT(DISTINCT i.incident_id) FILTER (WHERE i.status IN ('Resolved', 'Closed')) AS resolved_cases,
            COUNT(DISTINCT act.action_id) AS total_actions_logged
        FROM analysts AS a
        JOIN users AS u ON u.user_id = a.user_id
        LEFT JOIN incident_assignment AS ia ON ia.analyst_id = a.user_id
        LEFT JOIN incidents AS i ON i.incident_id = ia.incident_id
        LEFT JOIN actions AS act ON act.performed_by = a.user_id
        GROUP BY a.user_id, u.name, a.expertise
        ORDER BY resolved_cases DESC, active_assignments ASC;
        """
    )

    # 3. PostgreSQL Database-Level Roles, GRANT/REVOKE, and Row-Level Security (RLS)
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'cims_app') THEN
                CREATE ROLE cims_app NOLOGIN;
            END IF;
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'cims_readonly') THEN
                CREATE ROLE cims_readonly NOLOGIN;
            END IF;
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'cims_auditor') THEN
                CREATE ROLE cims_auditor NOLOGIN;
            END IF;
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'cims_reporting') THEN
                CREATE ROLE cims_reporting NOLOGIN;
            END IF;
        END $$;
        """
    )

    op.execute("GRANT USAGE ON SCHEMA public TO cims_app, cims_readonly, cims_auditor, cims_reporting;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO cims_app;")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cims_app;")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM PUBLIC, cims_app, cims_readonly, cims_auditor, cims_reporting;")

    op.execute(
        """
        GRANT SELECT ON
            v_incident_overview,
            v_active_assignments,
            v_sla_breach_report,
            v_analyst_workload,
            v_sla_policy_history,
            v_department_risk_summary,
            v_incident_resolution_metrics,
            v_asset_risk_profile,
            v_threat_actor_statistics,
            v_incident_status_timeline,
            v_analyst_performance
        TO cims_readonly, cims_reporting, cims_app;
        """
    )
    op.execute("GRANT SELECT ON audit_logs, audit_checkpoints, incident_status_history TO cims_auditor;")

    # Enable Row-Level Security on incidents (enforced for non-owner roles like cims_app)
    op.execute("ALTER TABLE incidents ENABLE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS p_incidents_rbac ON incidents;")
    op.execute(
        """
        CREATE POLICY p_incidents_rbac ON incidents
        USING (
            COALESCE(current_setting('app.current_user_role', true), 'ADMIN') = 'ADMIN'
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
        );
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS p_incidents_rbac ON incidents;")
        op.execute("ALTER TABLE incidents DISABLE ROW LEVEL SECURITY;")
        op.execute("DROP VIEW IF EXISTS v_analyst_performance;")
        op.execute("DROP VIEW IF EXISTS v_incident_status_timeline;")
        op.execute("DROP VIEW IF EXISTS v_threat_actor_statistics;")
        op.execute("DROP VIEW IF EXISTS v_asset_risk_profile;")
        op.execute("DROP VIEW IF EXISTS v_incident_resolution_metrics;")
        op.execute("DROP VIEW IF EXISTS v_department_risk_summary;")
        op.execute("DROP FUNCTION IF EXISTS sp_archive_incident(INTEGER, INTEGER);")
        op.execute("DROP FUNCTION IF EXISTS sp_escalate_incident(INTEGER, INTEGER, INTEGER);")
        op.execute("DROP FUNCTION IF EXISTS sp_resolve_incident(INTEGER, INTEGER, TEXT);")
        op.execute("DROP FUNCTION IF EXISTS sp_unassign_incident(INTEGER, INTEGER);")
        op.execute("DROP FUNCTION IF EXISTS sp_reassign_incident(INTEGER, INTEGER, INTEGER, VARCHAR);")
        op.execute("DROP FUNCTION IF EXISTS sp_assign_incident(INTEGER, INTEGER, INTEGER, VARCHAR);")

    op.drop_index("ix_audit_checkpoints_created_by", table_name="audit_checkpoints")
    op.drop_index("ix_audit_checkpoints_last_log_id", table_name="audit_checkpoints")
    op.drop_table("audit_checkpoints")

    op.drop_index("ix_incidents_archived_by", table_name="incidents")
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_constraint("fk_incidents_archived_by", type_="foreignkey")
        batch_op.drop_column("archived_by")
        batch_op.drop_column("archived_at")
