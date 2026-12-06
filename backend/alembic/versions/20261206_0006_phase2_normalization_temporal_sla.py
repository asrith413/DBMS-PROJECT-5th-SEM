"""Phase 2: Normalized lookup tables, analyst expertise, asset network addresses, and temporal SLA policies."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects.postgresql import INET


revision: str = "20261206_0006"
down_revision: str | None = "20261206_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Normalized lookup & subtype tables
    op.create_table(
        "departments",
        sa.Column("department_id", sa.Integer(), primary_key=True),
        sa.Column("department_name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint("department_name", name="uq_departments_name"),
    )

    op.create_table(
        "expertise",
        sa.Column("expertise_id", sa.Integer(), primary_key=True),
        sa.Column("expertise_name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.UniqueConstraint("expertise_name", name="uq_expertise_name"),
    )

    op.create_table(
        "analyst_expertise",
        sa.Column(
            "analyst_id",
            sa.Integer(),
            sa.ForeignKey("analysts.user_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "expertise_id",
            sa.Integer(),
            sa.ForeignKey("expertise.expertise_id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("proficiency_level", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("years_of_experience", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("proficiency_level BETWEEN 1 AND 5", name="proficiency_range"),
        sa.CheckConstraint("years_of_experience >= 0", name="experience_nonnegative"),
    )
    op.create_index("ix_analyst_expertise_expertise_id", "analyst_expertise", ["expertise_id"])

    op.create_table(
        "asset_types",
        sa.Column("asset_type_id", sa.Integer(), primary_key=True),
        sa.Column("type_name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.UniqueConstraint("type_name", name="uq_asset_types_name"),
    )

    op.create_table(
        "assignment_roles",
        sa.Column("role_id", sa.Integer(), primary_key=True),
        sa.Column("role_name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.UniqueConstraint("role_name", name="uq_assignment_roles_name"),
    )

    op.create_table(
        "sla_policies",
        sa.Column("policy_id", sa.Integer(), primary_key=True),
        sa.Column(
            "severity_id",
            sa.Integer(),
            sa.ForeignKey("severity.severity_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("response_hours", sa.Integer(), nullable=False),
        sa.Column("resolution_hours", sa.Integer(), nullable=False),
        sa.Column(
            "effective_from",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("effective_until", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("severity_id", "version", name="uq_sla_policy_severity_version"),
        sa.CheckConstraint("version > 0", name="sla_version_positive"),
        sa.CheckConstraint("response_hours > 0", name="sla_policy_response_positive"),
        sa.CheckConstraint("resolution_hours >= response_hours", name="sla_policy_resolution_valid"),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="sla_policy_effective_window_valid",
        ),
    )
    op.create_index("ix_sla_policies_severity_id", "sla_policies", ["severity_id"])

    op.create_table(
        "asset_network_addresses",
        sa.Column("address_id", sa.Integer(), primary_key=True),
        sa.Column(
            "asset_id",
            sa.Integer(),
            sa.ForeignKey("assets.asset_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ip_address",
            sa.String(45).with_variant(INET(), "postgresql"),
            nullable=False,
        ),
        sa.Column("interface_name", sa.String(64), nullable=False, server_default="eth0"),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "assigned_from",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("assigned_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "assigned_until IS NULL OR assigned_until >= assigned_from",
            name="asset_ip_window_valid",
        ),
    )
    op.create_index("ix_asset_network_addresses_asset_id", "asset_network_addresses", ["asset_id"])

    # 2. Add normalized FK columns & temporal SLA fields to existing tables
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_users_department_id", "departments", ["department_id"], ["department_id"], ondelete="RESTRICT"
        )
    op.create_index("ix_users_department_id", "users", ["department_id"])

    with op.batch_alter_table("assets") as batch_op:
        batch_op.add_column(sa.Column("asset_type_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_assets_asset_type_id", "asset_types", ["asset_type_id"], ["asset_type_id"], ondelete="RESTRICT"
        )
        batch_op.create_foreign_key(
            "fk_assets_department_id", "departments", ["department_id"], ["department_id"], ondelete="RESTRICT"
        )
    op.create_index("ix_assets_asset_type_id", "assets", ["asset_type_id"])
    op.create_index("ix_assets_department_id", "assets", ["department_id"])

    with op.batch_alter_table("incident_assignment") as batch_op:
        batch_op.add_column(sa.Column("role_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_assignment_role_id", "assignment_roles", ["role_id"], ["role_id"], ondelete="RESTRICT"
        )
    op.create_index("ix_incident_assignment_role_id", "incident_assignment", ["role_id"])

    with op.batch_alter_table("incidents") as batch_op:
        batch_op.add_column(sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("sla_policy_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_incidents_sla_policy_id", "sla_policies", ["sla_policy_id"], ["policy_id"], ondelete="RESTRICT"
        )
    op.create_index("ix_incidents_sla_policy_id", "incidents", ["sla_policy_id"])

    if not context.is_offline_mode():
        # Backfill departments
        op.execute(
            """
            INSERT INTO departments (department_name, description)
            SELECT DISTINCT d, 'Normalized organizational unit'
            FROM (
                SELECT department AS d FROM users WHERE department IS NOT NULL AND TRIM(department) <> ''
                UNION
                SELECT department AS d FROM assets WHERE department IS NOT NULL AND TRIM(department) <> ''
            ) AS sub
            ON CONFLICT (department_name) DO NOTHING;
            """
        )
        op.execute(
            """
            UPDATE users AS u
            SET department_id = d.department_id
            FROM departments AS d
            WHERE u.department = d.department_name AND u.department_id IS NULL;
            """
        )
        op.execute(
            """
            UPDATE assets AS a
            SET department_id = d.department_id
            FROM departments AS d
            WHERE a.department = d.department_name AND a.department_id IS NULL;
            """
        )

        # Backfill asset_types
        op.execute(
            """
            INSERT INTO asset_types (type_name, description)
            SELECT DISTINCT type, 'Normalized asset classification'
            FROM assets
            WHERE type IS NOT NULL AND TRIM(type) <> ''
            ON CONFLICT (type_name) DO NOTHING;
            """
        )
        op.execute(
            """
            UPDATE assets AS a
            SET asset_type_id = at.asset_type_id
            FROM asset_types AS at
            WHERE a.type = at.type_name AND a.asset_type_id IS NULL;
            """
        )

        # Backfill assignment_roles
        op.execute(
            """
            INSERT INTO assignment_roles (role_name, description)
            SELECT DISTINCT role, 'Normalized SOC assignment role'
            FROM incident_assignment
            WHERE role IS NOT NULL AND TRIM(role) <> ''
            ON CONFLICT (role_name) DO NOTHING;
            """
        )
        op.execute(
            """
            UPDATE incident_assignment AS ia
            SET role_id = ar.role_id
            FROM assignment_roles AS ar
            WHERE ia.role = ar.role_name AND ia.role_id IS NULL;
            """
        )

        # Backfill expertise & analyst_expertise
        op.execute(
            """
            INSERT INTO expertise (expertise_name, description)
            SELECT DISTINCT expertise, 'Normalized analyst domain expertise'
            FROM analysts
            WHERE expertise IS NOT NULL AND TRIM(expertise) <> ''
            ON CONFLICT (expertise_name) DO NOTHING;
            """
        )
        op.execute(
            """
            INSERT INTO analyst_expertise (analyst_id, expertise_id, proficiency_level, years_of_experience)
            SELECT a.user_id, e.expertise_id, 4, 3
            FROM analysts AS a
            JOIN expertise AS e ON e.expertise_name = a.expertise
            ON CONFLICT (analyst_id, expertise_id) DO NOTHING;
            """
        )

        # Backfill temporal sla_policies v1 for each severity
        op.execute(
            """
            INSERT INTO sla_policies (severity_id, version, response_hours, resolution_hours, effective_from, effective_until)
            SELECT severity_id, 1, response_sla_hours, resolution_sla_hours, TIMESTAMP WITH TIME ZONE '2020-01-01 00:00:00+00', NULL
            FROM severity
            ON CONFLICT (severity_id, version) DO NOTHING;
            """
        )
        op.execute(
            """
            UPDATE incidents AS i
            SET sla_policy_id = sp.policy_id
            FROM sla_policies AS sp
            WHERE i.severity_id = sp.severity_id AND sp.version = 1 AND i.sla_policy_id IS NULL;
            """
        )
        op.execute(
            """
            UPDATE incidents AS i
            SET first_response_at = (
                SELECT MIN(a.action_date) FROM actions AS a WHERE a.incident_id = i.incident_id
            )
            WHERE i.first_response_at IS NULL;
            """
        )

        # Backfill asset_network_addresses from assets.ip_address (PostgreSQL INET cast)
        if op.get_bind().dialect.name == "postgresql":
            op.execute(
                """
                INSERT INTO asset_network_addresses (asset_id, ip_address, interface_name, is_primary)
                SELECT asset_id, ip_address::inet, 'primary', TRUE
                FROM assets
                WHERE ip_address IS NOT NULL AND TRIM(ip_address) <> '';
                """
            )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE VIEW v_sla_policy_history AS
            SELECT
                sp.policy_id,
                s.severity_id,
                s.level AS severity_level,
                sp.version,
                sp.response_hours,
                sp.resolution_hours,
                sp.effective_from,
                sp.effective_until,
                (sp.effective_until IS NULL) AS is_current_policy,
                u.name AS created_by_name,
                sp.created_at
            FROM sla_policies AS sp
            JOIN severity AS s ON s.severity_id = sp.severity_id
            LEFT JOIN users AS u ON u.user_id = sp.created_by
            ORDER BY s.severity_id, sp.version DESC;
            """
        )

        op.execute("DROP VIEW IF EXISTS v_sla_breach_report;")
        op.execute(
            """
            CREATE VIEW v_sla_breach_report AS
            SELECT
                i.incident_id,
                i.title,
                i.status,
                s.level AS severity_level,
                i.reported_date,
                i.first_response_at,
                i.resolved_date,
                i.reported_date + make_interval(hours => COALESCE(sp.response_hours, s.response_sla_hours)) AS response_deadline,
                i.reported_date + make_interval(hours => COALESCE(sp.resolution_hours, s.resolution_sla_hours)) AS resolution_deadline,
                (
                    COALESCE(LEAST(i.first_response_at, fa.first_assigned_at), i.first_response_at, fa.first_assigned_at, CURRENT_TIMESTAMP) >
                    (i.reported_date + make_interval(hours => COALESCE(sp.response_hours, s.response_sla_hours)))
                ) AS response_breached,
                (
                    COALESCE(i.resolved_date, CURRENT_TIMESTAMP) >
                    (i.reported_date + make_interval(hours => COALESCE(sp.resolution_hours, s.resolution_sla_hours)))
                ) AS resolution_breached,
                (
                    (
                        COALESCE(LEAST(i.first_response_at, fa.first_assigned_at), i.first_response_at, fa.first_assigned_at, CURRENT_TIMESTAMP) >
                        (i.reported_date + make_interval(hours => COALESCE(sp.response_hours, s.response_sla_hours)))
                    )
                    OR
                    (
                        COALESCE(i.resolved_date, CURRENT_TIMESTAMP) >
                        (i.reported_date + make_interval(hours => COALESCE(sp.resolution_hours, s.resolution_sla_hours)))
                    )
                ) AS sla_breached
            FROM incidents AS i
            JOIN severity AS s ON s.severity_id = i.severity_id
            LEFT JOIN sla_policies AS sp ON sp.policy_id = i.sla_policy_id
            LEFT JOIN (
                SELECT incident_id, MIN(assigned_date) AS first_assigned_at
                FROM incident_assignment
                GROUP BY incident_id
            ) AS fa ON fa.incident_id = i.incident_id;
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP VIEW IF EXISTS v_sla_policy_history;")

    op.drop_index("ix_incidents_sla_policy_id", table_name="incidents")
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_constraint("fk_incidents_sla_policy_id", type_="foreignkey")
        batch_op.drop_column("sla_policy_id")
        batch_op.drop_column("first_response_at")

    op.drop_index("ix_incident_assignment_role_id", table_name="incident_assignment")
    with op.batch_alter_table("incident_assignment") as batch_op:
        batch_op.drop_constraint("fk_assignment_role_id", type_="foreignkey")
        batch_op.drop_column("role_id")

    op.drop_index("ix_assets_department_id", table_name="assets")
    op.drop_index("ix_assets_asset_type_id", table_name="assets")
    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_constraint("fk_assets_department_id", type_="foreignkey")
        batch_op.drop_constraint("fk_assets_asset_type_id", type_="foreignkey")
        batch_op.drop_column("department_id")
        batch_op.drop_column("asset_type_id")

    op.drop_index("ix_users_department_id", table_name="users")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("fk_users_department_id", type_="foreignkey")
        batch_op.drop_column("department_id")

    op.drop_index("ix_asset_network_addresses_asset_id", table_name="asset_network_addresses")
    op.drop_table("asset_network_addresses")
    op.drop_index("ix_sla_policies_severity_id", table_name="sla_policies")
    op.drop_table("sla_policies")
    op.drop_table("assignment_roles")
    op.drop_table("asset_types")
    op.drop_index("ix_analyst_expertise_expertise_id", table_name="analyst_expertise")
    op.drop_table("analyst_expertise")
    op.drop_table("expertise")
    op.drop_table("departments")
