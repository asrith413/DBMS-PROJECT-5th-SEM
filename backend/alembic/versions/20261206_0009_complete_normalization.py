"""Complete 3NF/BCNF normalization: remove legacy redundant columns and update views/functions/triggers."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op


revision: str = "20261206_0009"
down_revision: str | None = "20261206_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if not context.is_offline_mode():
        # 1. Backfill any missing users.department_id from users.department
        op.execute(
            """
            INSERT INTO departments (department_name, description)
            SELECT DISTINCT TRIM(u.department), 'Migrated from users.department'
            FROM users AS u
            WHERE u.department_id IS NULL
              AND u.department IS NOT NULL
              AND TRIM(u.department) <> ''
            ON CONFLICT (department_name) DO NOTHING;

            UPDATE users AS u
            SET department_id = d.department_id
            FROM departments AS d
            WHERE u.department_id IS NULL
              AND u.department IS NOT NULL
              AND TRIM(u.department) = d.department_name;
            """
        )

        # 2. Backfill any missing assets.asset_type_id, assets.department_id, and asset_network_addresses
        op.execute(
            """
            INSERT INTO asset_types (type_name, description)
            SELECT DISTINCT COALESCE(NULLIF(TRIM(a.type), ''), 'Unspecified'), 'Migrated from assets.type'
            FROM assets AS a
            WHERE a.asset_type_id IS NULL
            ON CONFLICT (type_name) DO NOTHING;

            UPDATE assets AS a
            SET asset_type_id = aty.asset_type_id
            FROM asset_types AS aty
            WHERE a.asset_type_id IS NULL
              AND COALESCE(NULLIF(TRIM(a.type), ''), 'Unspecified') = aty.type_name;

            INSERT INTO departments (department_name, description)
            SELECT DISTINCT COALESCE(NULLIF(TRIM(a.department), ''), 'Unassigned'), 'Migrated from assets.department'
            FROM assets AS a
            WHERE a.department_id IS NULL
            ON CONFLICT (department_name) DO NOTHING;

            UPDATE assets AS a
            SET department_id = d.department_id
            FROM departments AS d
            WHERE a.department_id IS NULL
              AND COALESCE(NULLIF(TRIM(a.department), ''), 'Unassigned') = d.department_name;

            INSERT INTO asset_network_addresses (asset_id, ip_address, interface_name, is_primary)
            SELECT a.asset_id, a.ip_address::inet, 'eth0', TRUE
            FROM assets AS a
            WHERE a.ip_address IS NOT NULL
              AND TRIM(a.ip_address) <> ''
              AND NOT EXISTS (
                  SELECT 1
                  FROM asset_network_addresses AS ana
                  WHERE ana.asset_id = a.asset_id
                    AND host(ana.ip_address) = host(a.ip_address::inet)
                    AND ana.assigned_until IS NULL
              );
            """
        )

    # 3a. Allow NULL for unverified analyst_expertise proficiency/experience before backfill
    op.alter_column("analyst_expertise", "proficiency_level", existing_type=sa.Integer(), nullable=True)
    op.alter_column("analyst_expertise", "years_of_experience", existing_type=sa.Integer(), nullable=True)
    op.drop_constraint("proficiency_range", "analyst_expertise", type_="check")
    op.drop_constraint("experience_nonnegative", "analyst_expertise", type_="check")
    op.create_check_constraint(
        "proficiency_range",
        "analyst_expertise",
        "proficiency_level IS NULL OR (proficiency_level BETWEEN 1 AND 5)",
    )
    op.create_check_constraint(
        "experience_nonnegative",
        "analyst_expertise",
        "years_of_experience IS NULL OR years_of_experience >= 0",
    )

    if not context.is_offline_mode():
        # 3b. Ensure every analyst has normalized expertise row(s); do not invent proficiency/experience
        op.execute(
            """
            INSERT INTO expertise (expertise_name, description)
            SELECT DISTINCT TRIM(a.expertise), 'Migrated from analysts.expertise'
            FROM analysts AS a
            WHERE a.expertise IS NOT NULL
              AND TRIM(a.expertise) <> ''
              AND NOT EXISTS (
                  SELECT 1 FROM analyst_expertise AS ae WHERE ae.analyst_id = a.user_id
              )
            ON CONFLICT (expertise_name) DO NOTHING;

            INSERT INTO analyst_expertise (analyst_id, expertise_id, proficiency_level, years_of_experience)
            SELECT a.user_id, e.expertise_id, NULL, NULL
            FROM analysts AS a
            JOIN expertise AS e ON e.expertise_name = TRIM(a.expertise)
            WHERE a.expertise IS NOT NULL
              AND TRIM(a.expertise) <> ''
              AND NOT EXISTS (
                  SELECT 1 FROM analyst_expertise AS ae WHERE ae.analyst_id = a.user_id
              )
            ON CONFLICT (analyst_id, expertise_id) DO NOTHING;
            """
        )

        # 4. Backfill any missing incident_assignment.role_id
        op.execute(
            """
            INSERT INTO assignment_roles (role_name, description)
            SELECT DISTINCT COALESCE(NULLIF(TRIM(ia.role), ''), 'Primary Analyst'), 'Migrated assignment role'
            FROM incident_assignment AS ia
            WHERE ia.role_id IS NULL
            ON CONFLICT (role_name) DO NOTHING;

            UPDATE incident_assignment AS ia
            SET role_id = ar.role_id
            FROM assignment_roles AS ar
            WHERE ia.role_id IS NULL
              AND COALESCE(NULLIF(TRIM(ia.role), ''), 'Primary Analyst') = ar.role_name;
            """
        )

        # 5. Ensure every severity has an active sla_policy and every incident has sla_policy_id
        op.execute(
            """
            INSERT INTO sla_policies (severity_id, version, response_hours, resolution_hours)
            SELECT s.severity_id, 1, s.response_sla_hours, s.resolution_sla_hours
            FROM severity AS s
            WHERE NOT EXISTS (
                SELECT 1
                FROM sla_policies AS sp
                WHERE sp.severity_id = s.severity_id
                  AND sp.effective_until IS NULL
            );

            UPDATE incidents AS i
            SET sla_policy_id = (
                SELECT sp.policy_id
                FROM sla_policies AS sp
                WHERE sp.severity_id = i.severity_id
                  AND sp.effective_until IS NULL
                ORDER BY sp.version DESC
                LIMIT 1
            )
            WHERE i.sla_policy_id IS NULL;
            """
        )

    # 7. Enforce NOT NULL on normalized FKs and temporal uniqueness indexes
    op.alter_column("assets", "asset_type_id", existing_type=sa.Integer(), nullable=False)
    op.alter_column("assets", "department_id", existing_type=sa.Integer(), nullable=False)
    op.alter_column("incident_assignment", "role_id", existing_type=sa.Integer(), nullable=False)
    op.alter_column("incidents", "sla_policy_id", existing_type=sa.Integer(), nullable=False)

    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_asset_primary_active_ip
        ON asset_network_addresses (asset_id)
        WHERE is_primary = TRUE AND assigned_until IS NULL;

        CREATE UNIQUE INDEX IF NOT EXISTS uq_active_network_ip
        ON asset_network_addresses (ip_address)
        WHERE assigned_until IS NULL;

        CREATE UNIQUE INDEX IF NOT EXISTS uq_sla_policy_one_active_per_severity
        ON sla_policies (severity_id)
        WHERE effective_until IS NULL;
        """
    )

    # 8. Replace legacy primary-analyst partial index with concurrency-safe trigger on role_id
    op.execute("DROP INDEX IF EXISTS uq_incident_one_active_primary_analyst;")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_enforce_single_primary_analyst()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_role_name VARCHAR;
        BEGIN
            IF NEW.ended_at IS NOT NULL THEN
                RETURN NEW;
            END IF;

            SELECT role_name INTO v_role_name
            FROM assignment_roles
            WHERE role_id = NEW.role_id;

            IF v_role_name = 'Primary Analyst' THEN
                PERFORM 1 FROM incidents WHERE incident_id = NEW.incident_id FOR UPDATE;
                IF EXISTS (
                    SELECT 1
                    FROM incident_assignment AS ia
                    JOIN assignment_roles AS ar ON ar.role_id = ia.role_id
                    WHERE ia.incident_id = NEW.incident_id
                      AND ia.ended_at IS NULL
                      AND ar.role_name = 'Primary Analyst'
                      AND ia.assignment_id <> COALESCE(NEW.assignment_id, -1)
                ) THEN
                    RAISE EXCEPTION 'Incident % already has an active Primary Analyst', NEW.incident_id;
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;

        DROP TRIGGER IF EXISTS trg_enforce_single_primary_analyst ON incident_assignment;
        CREATE TRIGGER trg_enforce_single_primary_analyst
        BEFORE INSERT OR UPDATE OF incident_id, role_id, ended_at
        ON incident_assignment
        FOR EACH ROW
        EXECUTE FUNCTION fn_enforce_single_primary_analyst();
        """
    )

    # 9. Enforce consistency between incidents.severity_id and incidents.sla_policy_id
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_validate_incident_sla_policy()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_policy_severity_id INTEGER;
        BEGIN
            SELECT severity_id INTO v_policy_severity_id
            FROM sla_policies
            WHERE policy_id = NEW.sla_policy_id;

            IF v_policy_severity_id IS NULL THEN
                RAISE EXCEPTION 'SLA policy % not found', NEW.sla_policy_id;
            END IF;
            IF v_policy_severity_id <> NEW.severity_id THEN
                RAISE EXCEPTION 'SLA policy % belongs to severity %, not %',
                    NEW.sla_policy_id, v_policy_severity_id, NEW.severity_id;
            END IF;
            RETURN NEW;
        END;
        $$;

        DROP TRIGGER IF EXISTS trg_validate_incident_sla_policy ON incidents;
        CREATE TRIGGER trg_validate_incident_sla_policy
        BEFORE INSERT OR UPDATE OF severity_id, sla_policy_id
        ON incidents
        FOR EACH ROW
        EXECUTE FUNCTION fn_validate_incident_sla_policy();
        """
    )

    # 10. Remove obsolete workload sync trigger (workload is derived via v_analyst_workload)
    op.execute("DROP TRIGGER IF EXISTS trg_sync_analyst_workload ON incident_assignment;")
    op.execute("DROP FUNCTION IF EXISTS fn_sync_analyst_workload();")

    # 11. Update stored procedures to use normalized role_id and sla_policies without legacy columns
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sp_assign_incident(
            p_incident_id INTEGER,
            p_analyst_id INTEGER,
            p_assigned_by INTEGER,
            p_role VARCHAR DEFAULT 'Primary Analyst'
        )
        RETURNS INTEGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_status VARCHAR;
            v_role_id INTEGER;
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

            SELECT role_id INTO v_role_id
            FROM assignment_roles
            WHERE role_name = COALESCE(NULLIF(TRIM(p_role), ''), 'Primary Analyst');

            IF v_role_id IS NULL THEN
                INSERT INTO assignment_roles (role_name, description)
                VALUES (COALESCE(NULLIF(TRIM(p_role), ''), 'Primary Analyst'), 'Auto-registered assignment role')
                ON CONFLICT (role_name) DO UPDATE SET role_name = EXCLUDED.role_name
                RETURNING role_id INTO v_role_id;
            END IF;

            INSERT INTO incident_assignment (incident_id, analyst_id, role_id)
            VALUES (p_incident_id, p_analyst_id, v_role_id)
            RETURNING assignment_id INTO v_assignment_id;

            IF v_status = 'Open' THEN
                UPDATE incidents SET status = 'Assigned' WHERE incident_id = p_incident_id;
                INSERT INTO incident_status_history (incident_id, old_status, new_status, changed_by, reason)
                VALUES (p_incident_id, 'Open', 'Assigned', p_assigned_by, 'Assigned via sp_assign_incident');
            END IF;

            RETURN v_assignment_id;
        END;
        $$;

        CREATE OR REPLACE FUNCTION sp_reassign_incident(
            p_assignment_id INTEGER,
            p_new_analyst_id INTEGER,
            p_performed_by INTEGER,
            p_role VARCHAR DEFAULT NULL
        )
        RETURNS INTEGER
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_prev incident_assignment%ROWTYPE;
            v_role_id INTEGER;
            v_new_assignment_id INTEGER;
        BEGIN
            SELECT * INTO v_prev FROM incident_assignment WHERE assignment_id = p_assignment_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Assignment % not found', p_assignment_id;
            END IF;
            IF v_prev.ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'Assignment % has already ended', p_assignment_id;
            END IF;

            IF NULLIF(TRIM(p_role), '') IS NOT NULL THEN
                SELECT role_id INTO v_role_id
                FROM assignment_roles
                WHERE role_name = TRIM(p_role);
                IF v_role_id IS NULL THEN
                    INSERT INTO assignment_roles (role_name, description)
                    VALUES (TRIM(p_role), 'Auto-registered assignment role')
                    ON CONFLICT (role_name) DO UPDATE SET role_name = EXCLUDED.role_name
                    RETURNING role_id INTO v_role_id;
                END IF;
            ELSE
                v_role_id := v_prev.role_id;
            END IF;

            UPDATE incident_assignment
            SET ended_at = CURRENT_TIMESTAMP, ended_by = p_performed_by
            WHERE assignment_id = p_assignment_id;

            INSERT INTO incident_assignment (incident_id, analyst_id, role_id)
            VALUES (v_prev.incident_id, p_new_analyst_id, v_role_id)
            RETURNING assignment_id INTO v_new_assignment_id;

            RETURN v_new_assignment_id;
        END;
        $$;
        """
    )

    # 12. Rebuild dependent SQL views on normalized relations before dropping legacy columns
    op.execute(
        """
        DROP VIEW IF EXISTS v_active_assignments CASCADE;
        CREATE VIEW v_active_assignments AS
        SELECT
            ia.assignment_id,
            ia.incident_id,
            i.title AS incident_title,
            i.status AS incident_status,
            ia.analyst_id,
            u.name AS analyst_name,
            COALESCE(STRING_AGG(DISTINCT e.expertise_name, ', ' ORDER BY e.expertise_name), 'Generalist') AS expertise,
            (
                SELECT COUNT(*)::integer
                FROM incident_assignment AS ia2
                JOIN incidents AS i2 ON i2.incident_id = ia2.incident_id
                WHERE ia2.analyst_id = ia.analyst_id
                  AND ia2.ended_at IS NULL
                  AND i2.status NOT IN ('Resolved', 'Closed')
            ) AS workload,
            ar.role_name AS assignment_role,
            ia.assigned_date
        FROM incident_assignment AS ia
        JOIN incidents AS i ON i.incident_id = ia.incident_id
        JOIN analysts AS a ON a.user_id = ia.analyst_id
        JOIN users AS u ON u.user_id = a.user_id
        JOIN assignment_roles AS ar ON ar.role_id = ia.role_id
        LEFT JOIN analyst_expertise AS ae ON ae.analyst_id = a.user_id
        LEFT JOIN expertise AS e ON e.expertise_id = ae.expertise_id
        WHERE ia.ended_at IS NULL
          AND i.status NOT IN ('Resolved', 'Closed')
        GROUP BY ia.assignment_id, ia.incident_id, i.title, i.status, ia.analyst_id, u.name, ar.role_name, ia.assigned_date;

        DROP VIEW IF EXISTS v_analyst_performance CASCADE;
        CREATE VIEW v_analyst_performance AS
        SELECT
            a.user_id AS analyst_id,
            u.name AS analyst_name,
            COALESCE(STRING_AGG(DISTINCT e.expertise_name, ', ' ORDER BY e.expertise_name), 'Generalist') AS expertise,
            COUNT(DISTINCT ia.assignment_id) AS total_assignments,
            COUNT(DISTINCT ia.assignment_id) FILTER (
                WHERE ia.ended_at IS NULL AND i.status NOT IN ('Resolved', 'Closed')
            ) AS active_assignments,
            COUNT(DISTINCT i.incident_id) FILTER (
                WHERE i.status IN ('Resolved', 'Closed')
            ) AS resolved_cases,
            COUNT(DISTINCT act.action_id) AS total_actions_logged
        FROM analysts AS a
        JOIN users AS u ON u.user_id = a.user_id
        LEFT JOIN analyst_expertise AS ae ON ae.analyst_id = a.user_id
        LEFT JOIN expertise AS e ON e.expertise_id = ae.expertise_id
        LEFT JOIN incident_assignment AS ia ON ia.analyst_id = a.user_id
        LEFT JOIN incidents AS i ON i.incident_id = ia.incident_id
        LEFT JOIN actions AS act ON act.performed_by = a.user_id
        GROUP BY a.user_id, u.name
        ORDER BY resolved_cases DESC, active_assignments ASC;

        DROP VIEW IF EXISTS v_analyst_workload CASCADE;
        CREATE VIEW v_analyst_workload AS
        SELECT
            a.user_id AS analyst_id,
            u.name AS analyst_name,
            u.email AS analyst_email,
            COALESCE(STRING_AGG(DISTINCT e.expertise_name, ', ' ORDER BY e.expertise_name), 'Generalist') AS expertise,
            COUNT(DISTINCT ia.assignment_id) FILTER (
                WHERE ia.ended_at IS NULL AND i.status NOT IN ('Resolved', 'Closed')
            )::integer AS derived_active_workload
        FROM analysts AS a
        JOIN users AS u ON u.user_id = a.user_id
        LEFT JOIN analyst_expertise AS ae ON ae.analyst_id = a.user_id
        LEFT JOIN expertise AS e ON e.expertise_id = ae.expertise_id
        LEFT JOIN incident_assignment AS ia ON ia.analyst_id = a.user_id
        LEFT JOIN incidents AS i ON i.incident_id = ia.incident_id
        GROUP BY a.user_id, u.name, u.email
        ORDER BY derived_active_workload ASC, a.user_id ASC;

        DROP VIEW IF EXISTS v_asset_risk_profile CASCADE;
        CREATE VIEW v_asset_risk_profile AS
        SELECT
            a.asset_id,
            a.name AS asset_name,
            aty.type_name AS asset_type,
            host(ana.ip_address) AS ip_address,
            d.department_name AS department,
            COUNT(DISTINCT ia.incident_id) AS linked_incidents,
            COUNT(DISTINCT ia.incident_id) FILTER (
                WHERE s.level IN ('High', 'Critical')
            ) AS high_critical_incidents
        FROM assets AS a
        JOIN asset_types AS aty ON aty.asset_type_id = a.asset_type_id
        JOIN departments AS d ON d.department_id = a.department_id
        LEFT JOIN asset_network_addresses AS ana
            ON ana.asset_id = a.asset_id AND ana.is_primary = TRUE AND ana.assigned_until IS NULL
        LEFT JOIN incident_assets AS ia ON ia.asset_id = a.asset_id
        LEFT JOIN incidents AS i ON i.incident_id = ia.incident_id
        LEFT JOIN severity AS s ON s.severity_id = i.severity_id
        GROUP BY a.asset_id, a.name, aty.type_name, ana.ip_address, d.department_name
        ORDER BY high_critical_incidents DESC, linked_incidents DESC, a.asset_id ASC;

        DROP VIEW IF EXISTS v_department_risk_summary CASCADE;
        CREATE VIEW v_department_risk_summary AS
        SELECT
            d.department_name,
            COUNT(DISTINCT i.incident_id) AS total_incidents,
            COUNT(DISTINCT i.incident_id) FILTER (WHERE s.level = 'Critical') AS critical_incidents,
            COUNT(DISTINCT i.incident_id) FILTER (WHERE i.status NOT IN ('Resolved', 'Closed')) AS active_incidents,
            COUNT(DISTINCT a.asset_id) AS department_assets
        FROM departments AS d
        LEFT JOIN users AS u ON u.department_id = d.department_id
        LEFT JOIN incidents AS i ON i.reported_by = u.user_id
        LEFT JOIN severity AS s ON s.severity_id = i.severity_id
        LEFT JOIN assets AS a ON a.department_id = d.department_id
        GROUP BY d.department_id, d.department_name
        ORDER BY critical_incidents DESC, total_incidents DESC;

        DROP VIEW IF EXISTS v_incident_overview CASCADE;
        CREATE VIEW v_incident_overview AS
        SELECT
            i.incident_id,
            i.title,
            i.status,
            it.name AS incident_type,
            s.level AS severity_level,
            sp.response_hours AS response_sla_hours,
            sp.resolution_hours AS resolution_sla_hours,
            u.name AS reporter_name,
            d.department_name AS reporter_department,
            i.reported_date,
            i.resolved_date,
            i.reported_date + make_interval(hours => sp.response_hours) AS response_deadline,
            i.reported_date + make_interval(hours => sp.resolution_hours) AS resolution_deadline
        FROM incidents AS i
        JOIN incident_types AS it ON it.type_id = i.type_id
        JOIN severity AS s ON s.severity_id = i.severity_id
        JOIN sla_policies AS sp ON sp.policy_id = i.sla_policy_id
        JOIN users AS u ON u.user_id = i.reported_by
        LEFT JOIN departments AS d ON d.department_id = u.department_id;

        DROP VIEW IF EXISTS v_incident_resolution_metrics CASCADE;
        CREATE VIEW v_incident_resolution_metrics AS
        SELECT
            s.level AS severity_level,
            COUNT(i.incident_id) AS total_cases,
            COUNT(i.incident_id) FILTER (WHERE i.resolved_date IS NOT NULL) AS resolved_cases,
            ROUND(AVG(EXTRACT(EPOCH FROM (i.resolved_date - i.reported_date)) / 3600.0), 2) AS avg_resolution_hours,
            ROUND(AVG(EXTRACT(EPOCH FROM (i.first_response_at - i.reported_date)) / 3600.0), 2) AS avg_first_response_hours
        FROM severity AS s
        LEFT JOIN sla_policies AS active_sp
            ON active_sp.severity_id = s.severity_id AND active_sp.effective_until IS NULL
        LEFT JOIN incidents AS i ON i.severity_id = s.severity_id
        GROUP BY s.severity_id, s.level, active_sp.resolution_hours
        ORDER BY COALESCE(active_sp.resolution_hours, s.severity_id) DESC;

        DROP VIEW IF EXISTS v_sla_breach_report CASCADE;
        CREATE VIEW v_sla_breach_report AS
        SELECT
            i.incident_id,
            i.title,
            i.status,
            s.level AS severity_level,
            i.reported_date,
            i.first_response_at,
            i.resolved_date,
            i.reported_date + make_interval(hours => sp.response_hours) AS response_deadline,
            i.reported_date + make_interval(hours => sp.resolution_hours) AS resolution_deadline,
            COALESCE(LEAST(i.first_response_at, fa.first_assigned_at), i.first_response_at, fa.first_assigned_at, CURRENT_TIMESTAMP)
                > (i.reported_date + make_interval(hours => sp.response_hours)) AS response_breached,
            COALESCE(i.resolved_date, CURRENT_TIMESTAMP)
                > (i.reported_date + make_interval(hours => sp.resolution_hours)) AS resolution_breached,
            (
                COALESCE(LEAST(i.first_response_at, fa.first_assigned_at), i.first_response_at, fa.first_assigned_at, CURRENT_TIMESTAMP)
                    > (i.reported_date + make_interval(hours => sp.response_hours))
                OR COALESCE(i.resolved_date, CURRENT_TIMESTAMP)
                    > (i.reported_date + make_interval(hours => sp.resolution_hours))
            ) AS sla_breached
        FROM incidents AS i
        JOIN severity AS s ON s.severity_id = i.severity_id
        JOIN sla_policies AS sp ON sp.policy_id = i.sla_policy_id
        LEFT JOIN (
            SELECT incident_id, MIN(assigned_date) AS first_assigned_at
            FROM incident_assignment
            GROUP BY incident_id
        ) AS fa ON fa.incident_id = i.incident_id;

        CREATE OR REPLACE FUNCTION fn_incident_sla_breached(p_incident_id INTEGER)
        RETURNS BOOLEAN
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            v_breached BOOLEAN;
        BEGIN
            SELECT sla_breached
            INTO v_breached
            FROM v_sla_breach_report
            WHERE incident_id = p_incident_id;

            RETURN COALESCE(v_breached, FALSE);
        END;
        $$;
        """
    )

    # 13. Contract: Drop redundant legacy columns and obsolete constraints
    op.drop_column("users", "department")

    op.drop_column("assets", "type")
    op.drop_column("assets", "department")
    op.drop_column("assets", "ip_address")

    op.drop_constraint("analyst_workload_nonnegative", "analysts", type_="check")
    op.drop_column("analysts", "expertise")
    op.drop_column("analysts", "workload")

    op.drop_column("incident_assignment", "role")

    op.drop_constraint("response_sla_positive", "severity", type_="check")
    op.drop_constraint("resolution_sla_positive", "severity", type_="check")
    op.drop_constraint("resolution_not_shorter_than_response", "severity", type_="check")
    op.drop_column("severity", "response_sla_hours")
    op.drop_column("severity", "resolution_sla_hours")


def downgrade() -> None:
    raise NotImplementedError(
        "Irreversible contraction migration 20261206_0009: restore from backup if rollback is required."
    )
