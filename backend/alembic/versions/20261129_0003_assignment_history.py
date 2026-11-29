"""Track assignment endings and allow repeat assignments after a handoff."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op


revision: str = "20261129_0003"
down_revision: str | None = "20261122_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("incident_assignment") as batch_op:
        batch_op.add_column(sa.Column("ended_at", sa.DateTime(timezone=True)))
        batch_op.add_column(sa.Column("ended_by", sa.Integer()))
        batch_op.create_foreign_key(
            "fk_assignment_ended_by", "users", ["ended_by"], ["user_id"], ondelete="RESTRICT"
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_incident_assignment_assignment_valid_end"),
            "(ended_at IS NULL AND ended_by IS NULL) OR "
            "(ended_at IS NOT NULL AND ended_by IS NOT NULL AND ended_at >= assigned_date)",
        )
        batch_op.drop_constraint("uq_incident_assignment_incident_analyst_once", type_="unique")
    op.create_index("ix_incident_assignment_ended_by", "incident_assignment", ["ended_by"])
    active = sa.text("ended_at IS NULL")
    op.create_index(
        "uq_incident_assignment_active_analyst",
        "incident_assignment",
        ["incident_id", "analyst_id"],
        unique=True,
        postgresql_where=active,
        sqlite_where=active,
    )


def downgrade() -> None:
    if not context.is_offline_mode() and op.get_bind().execute(
        sa.text("SELECT 1 FROM incident_assignment WHERE ended_at IS NOT NULL LIMIT 1")
    ).first():
        raise RuntimeError("Downgrade would discard assignment history.")
    op.drop_index("uq_incident_assignment_active_analyst", table_name="incident_assignment")
    op.drop_index("ix_incident_assignment_ended_by", table_name="incident_assignment")
    with op.batch_alter_table("incident_assignment") as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_incident_assignment_assignment_valid_end"), type_="check")
        batch_op.drop_constraint("fk_assignment_ended_by", type_="foreignkey")
        batch_op.create_unique_constraint(
            "uq_incident_assignment_incident_analyst_once", ["incident_id", "analyst_id"]
        )
        batch_op.drop_column("ended_by")
        batch_op.drop_column("ended_at")
