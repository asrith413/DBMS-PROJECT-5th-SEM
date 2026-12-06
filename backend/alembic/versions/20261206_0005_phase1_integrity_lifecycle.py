"""Phase 1: Workload consistency, DB lifecycle triggers, status history, and constraints."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op


revision: str = "20261206_0005"
down_revision: str | None = "20261206_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

status_enum = sa.Enum(
    "Open",
    "Assigned",
    "Under Investigation",
    "In Progress",
    "Resolved",
    "Closed",
    name="incident_status_enum",
    native_enum=False,
    create_constraint=False,
)


def upgrade() -> None:
    # 1. Create incident_status_history table
    op.create_table(
        "incident_status_history",
        sa.Column("history_id", sa.Integer(), primary_key=True),
        sa.Column(
            "incident_id",
            sa.Integer(),
            sa.ForeignKey("incidents.incident_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("old_status", status_enum, nullable=True),
        sa.Column("new_status", status_enum, nullable=False),
        sa.Column(
            "changed_by",
            sa.Integer(),
            sa.ForeignKey("users.user_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_incident_status_history_incident_id",
        "incident_status_history",
        ["incident_id"],
    )
    op.create_index(
        "ix_incident_status_history_changed_by",
        "incident_status_history",
        ["changed_by"],
    )
    op.create_index(
        "ix_status_history_incident_changed",
        "incident_status_history",
        ["incident_id", "changed_at"],
    )

    if not context.is_offline_mode():
        # Backfill resolved_date on any Resolved/Closed incidents missing it
        op.execute(
            """
            UPDATE incidents
            SET resolved_date = reported_date
            WHERE status IN ('Resolved', 'Closed') AND resolved_date IS NULL;
            """
        )
        # End active assignments on already Resolved/Closed incidents
        op.execute(
            """
            UPDATE incident_assignment AS ia
            SET ended_at = COALESCE(i.resolved_date, CURRENT_TIMESTAMP),
                ended_by = i.reported_by
            FROM incidents AS i
            WHERE ia.incident_id = i.incident_id
              AND i.status IN ('Resolved', 'Closed')
              AND ia.ended_at IS NULL;
            """
        )
        # Recompute analysts.workload from active unresolved assignments
        op.execute(
            """
            UPDATE analysts AS a
            SET workload = COALESCE((
                SELECT COUNT(*)
                FROM incident_assignment AS ia
                JOIN incidents AS i ON i.incident_id = ia.incident_id
                WHERE ia.analyst_id = a.user_id
                  AND ia.ended_at IS NULL
                  AND i.status NOT IN ('Resolved', 'Closed')
            ), 0);
            """
        )
        # Seed initial status history for existing incidents
        op.execute(
            """
            INSERT INTO incident_status_history (incident_id, old_status, new_status, changed_by, reason, changed_at)
            SELECT incident_id, NULL, status, reported_by, 'Baseline migration snapshot', reported_date
            FROM incidents;
            """
        )

    # 2. Strengthen constraints
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.create_check_constraint(
            "resolved_status_requires_date",
            "status NOT IN ('Resolved', 'Closed') OR resolved_date IS NOT NULL",
        )

    active_primary = sa.text("ended_at IS NULL AND role = 'Primary Analyst'")
    op.create_index(
        "uq_incident_one_active_primary_analyst",
        "incident_assignment",
        ["incident_id"],
        unique=True,
        postgresql_where=active_primary,
        sqlite_where=active_primary,
    )

    if op.get_bind().dialect.name != "postgresql":
        return

    # 3. PostgreSQL views: v_analyst_workload & updated v_active_assignments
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
        WHERE ia.ended_at IS NULL
          AND i.status NOT IN ('Resolved', 'Closed');
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_analyst_workload AS
        SELECT
            a.user_id AS analyst_id,
            u.name AS analyst_name,
            u.email AS analyst_email,
            a.expertise,
            a.workload AS stored_workload,
            COUNT(ia.assignment_id) FILTER (
                WHERE ia.ended_at IS NULL
                  AND i.status NOT IN ('Resolved', 'Closed')
            )::INTEGER AS derived_active_workload
        FROM analysts AS a
        JOIN users AS u ON u.user_id = a.user_id
        LEFT JOIN incident_assignment AS ia ON ia.analyst_id = a.user_id
        LEFT JOIN incidents AS i ON i.incident_id = ia.incident_id
        GROUP BY a.user_id, u.name, u.email, a.expertise, a.workload
        ORDER BY derived_active_workload ASC, a.user_id ASC;
        """
    )

    # 4. PostgreSQL trigger: validate incident status transitions & resolved_date
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_validate_incident_transition()
        RETURNS TRIGGER AS $$
        DECLARE
            v_active_assignments INTEGER;
        BEGIN
            IF OLD.status = 'Closed' AND NEW.status IS DISTINCT FROM OLD.status THEN
                RAISE EXCEPTION 'Closed incidents cannot transition to %', NEW.status;
            END IF;

            IF NEW.status IS DISTINCT FROM OLD.status THEN
                IF NOT (
                    (OLD.status = 'Open' AND NEW.status = 'Assigned') OR
                    (OLD.status = 'Assigned' AND NEW.status = 'Under Investigation') OR
                    (OLD.status = 'Under Investigation' AND NEW.status = 'In Progress') OR
                    (OLD.status = 'In Progress' AND NEW.status = 'Resolved') OR
                    (OLD.status = 'Resolved' AND NEW.status = 'Closed')
                ) THEN
                    RAISE EXCEPTION 'Invalid status transition from % to %', OLD.status, NEW.status;
                END IF;

                IF NEW.status = 'Assigned' THEN
                    SELECT COUNT(*) INTO v_active_assignments
                    FROM incident_assignment
                    WHERE incident_id = NEW.incident_id AND ended_at IS NULL;
                    IF v_active_assignments = 0 THEN
                        RAISE EXCEPTION 'Incident % requires at least one active assignment to move to Assigned', NEW.incident_id;
                    END IF;
                END IF;

                IF NEW.status = 'Resolved' AND NEW.resolved_date IS NULL THEN
                    NEW.resolved_date := CURRENT_TIMESTAMP;
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_validate_incident_transition ON incidents;
        CREATE TRIGGER trg_validate_incident_transition
        BEFORE UPDATE OF status ON incidents
        FOR EACH ROW
        EXECUTE FUNCTION fn_validate_incident_transition();
        """
    )

    # 5. PostgreSQL trigger: validate analyst role belongs only to ANALYST users
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_validate_analyst_role()
        RETURNS TRIGGER AS $$
        DECLARE
            v_role VARCHAR;
        BEGIN
            SELECT role INTO v_role FROM users WHERE user_id = NEW.user_id;
            IF v_role IS DISTINCT FROM 'ANALYST' THEN
                RAISE EXCEPTION 'Analyst profile requires user % to have role ANALYST (found %)', NEW.user_id, v_role;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_validate_analyst_role ON analysts;
        CREATE TRIGGER trg_validate_analyst_role
        BEFORE INSERT OR UPDATE ON analysts
        FOR EACH ROW
        EXECUTE FUNCTION fn_validate_analyst_role();
        """
    )

    # 6. PostgreSQL trigger: sync analysts.workload from active unresolved assignments
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_sync_analyst_workload()
        RETURNS TRIGGER AS $$
        DECLARE
            v_analyst_id INTEGER;
        BEGIN
            IF TG_OP IN ('INSERT', 'UPDATE') THEN
                v_analyst_id := NEW.analyst_id;
                UPDATE analysts
                SET workload = (
                    SELECT COUNT(*)
                    FROM incident_assignment AS ia
                    JOIN incidents AS i ON i.incident_id = ia.incident_id
                    WHERE ia.analyst_id = v_analyst_id
                      AND ia.ended_at IS NULL
                      AND i.status NOT IN ('Resolved', 'Closed')
                )
                WHERE user_id = v_analyst_id;
            END IF;
            IF TG_OP IN ('UPDATE', 'DELETE') AND (TG_OP = 'DELETE' OR OLD.analyst_id IS DISTINCT FROM NEW.analyst_id) THEN
                v_analyst_id := OLD.analyst_id;
                UPDATE analysts
                SET workload = (
                    SELECT COUNT(*)
                    FROM incident_assignment AS ia
                    JOIN incidents AS i ON i.incident_id = ia.incident_id
                    WHERE ia.analyst_id = v_analyst_id
                      AND ia.ended_at IS NULL
                      AND i.status NOT IN ('Resolved', 'Closed')
                )
                WHERE user_id = v_analyst_id;
            END IF;
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_sync_analyst_workload ON incident_assignment;
        CREATE TRIGGER trg_sync_analyst_workload
        AFTER INSERT OR UPDATE OR DELETE ON incident_assignment
        FOR EACH ROW
        EXECUTE FUNCTION fn_sync_analyst_workload();
        """
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_sync_analyst_workload ON incident_assignment;")
        op.execute("DROP FUNCTION IF EXISTS fn_sync_analyst_workload();")
        op.execute("DROP TRIGGER IF EXISTS trg_validate_analyst_role ON analysts;")
        op.execute("DROP FUNCTION IF EXISTS fn_validate_analyst_role();")
        op.execute("DROP TRIGGER IF EXISTS trg_validate_incident_transition ON incidents;")
        op.execute("DROP FUNCTION IF EXISTS fn_validate_incident_transition();")
        op.execute("DROP VIEW IF EXISTS v_analyst_workload;")

    op.drop_index("uq_incident_one_active_primary_analyst", table_name="incident_assignment")
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_constraint("resolved_status_requires_date", type_="check")

    op.drop_index("ix_status_history_incident_changed", table_name="incident_status_history")
    op.drop_index("ix_incident_status_history_changed_by", table_name="incident_status_history")
    op.drop_index("ix_incident_status_history_incident_id", table_name="incident_status_history")
    op.drop_table("incident_status_history")
