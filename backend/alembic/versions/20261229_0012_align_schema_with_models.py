"""Drop invented skill defaults and index sla_policies.created_by.

Migration 0009 made proficiency_level and years_of_experience nullable so that
unverified skills stay NULL, but left the old defaults of 3 and 1 in place, so an
INSERT that omitted them still stored invented values. Existing rows are unchanged.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20261229_0012"
down_revision: str | None = "20261227_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for column in ("proficiency_level", "years_of_experience"):
        op.alter_column(
            "analyst_expertise", column, existing_type=sa.Integer(), server_default=None
        )
    op.create_index("ix_sla_policies_created_by", "sla_policies", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_sla_policies_created_by", table_name="sla_policies")
    for column, default in (("proficiency_level", "3"), ("years_of_experience", "1")):
        op.alter_column(
            "analyst_expertise", column, existing_type=sa.Integer(), server_default=default
        )
