"""Add audit_logs immutability trigger, SQL views, and SLA stored function."""

from collections.abc import Sequence

from alembic import op


revision: str = "20261206_0004"
down_revision: str | None = "20261129_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_prevent_audit_log_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only and immutable (% is not allowed)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
        CREATE TRIGGER trg_audit_logs_immutable
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION fn_prevent_audit_log_mutation();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_incident_overview AS
        SELECT
            i.incident_id,
            i.title,
            i.status,
            it.name AS incident_type,
            s.level AS severity_level,
            s.response_sla_hours,
            s.resolution_sla_hours,
            u.name AS reporter_name,
            u.department AS reporter_department,
            i.reported_date,
            i.resolved_date,
            i.reported_date + make_interval(hours => s.response_sla_hours) AS response_deadline,
            i.reported_date + make_interval(hours => s.resolution_sla_hours) AS resolution_deadline
        FROM incidents AS i
        JOIN incident_types AS it ON it.type_id = i.type_id
        JOIN severity AS s ON s.severity_id = i.severity_id
        JOIN users AS u ON u.user_id = i.reported_by;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_active_assignments AS
        SELECT
            ia.assignment_id,
            ia.incident_id,
            i.title AS incident_title,
            i.status AS incident_status,
            ia.analyst_id,
            u.name AS analyst_name,
            a.expertise,
            a.workload,
            ia.role AS assignment_role,
            ia.assigned_date
        FROM incident_assignment AS ia
        JOIN incidents AS i ON i.incident_id = ia.incident_id
        JOIN analysts AS a ON a.user_id = ia.analyst_id
        JOIN users AS u ON u.user_id = a.user_id
        WHERE ia.ended_at IS NULL;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_sla_breach_report AS
        SELECT
            i.incident_id,
            i.title,
            i.status,
            s.level AS severity_level,
            i.reported_date,
            i.resolved_date,
            i.reported_date + make_interval(hours => s.response_sla_hours) AS response_deadline,
            i.reported_date + make_interval(hours => s.resolution_sla_hours) AS resolution_deadline,
            (
                COALESCE(fa.first_assigned_at, CURRENT_TIMESTAMP) >
                (i.reported_date + make_interval(hours => s.response_sla_hours))
            ) AS response_breached,
            (
                COALESCE(i.resolved_date, CURRENT_TIMESTAMP) >
                (i.reported_date + make_interval(hours => s.resolution_sla_hours))
            ) AS resolution_breached,
            (
                (
                    COALESCE(fa.first_assigned_at, CURRENT_TIMESTAMP) >
                    (i.reported_date + make_interval(hours => s.response_sla_hours))
                )
                OR
                (
                    COALESCE(i.resolved_date, CURRENT_TIMESTAMP) >
                    (i.reported_date + make_interval(hours => s.resolution_sla_hours))
                )
            ) AS sla_breached
        FROM incidents AS i
        JOIN severity AS s ON s.severity_id = i.severity_id
        LEFT JOIN (
            SELECT incident_id, MIN(assigned_date) AS first_assigned_at
            FROM incident_assignment
            GROUP BY incident_id
        ) AS fa ON fa.incident_id = i.incident_id;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_incident_sla_breached(p_incident_id INTEGER)
        RETURNS BOOLEAN AS $$
        DECLARE
            v_breached BOOLEAN;
        BEGIN
            SELECT sla_breached
            INTO v_breached
            FROM v_sla_breach_report
            WHERE incident_id = p_incident_id;

            RETURN COALESCE(v_breached, FALSE);
        END;
        $$ LANGUAGE plpgsql STABLE;
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    op.execute("DROP FUNCTION IF EXISTS fn_incident_sla_breached(INTEGER);")
    op.execute("DROP VIEW IF EXISTS v_sla_breach_report;")
    op.execute("DROP VIEW IF EXISTS v_active_assignments;")
    op.execute("DROP VIEW IF EXISTS v_incident_overview;")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS fn_prevent_audit_log_mutation();")
