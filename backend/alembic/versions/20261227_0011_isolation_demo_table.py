"""Add a scratch table for the Database Lab's isolation-level demonstration.

Write skew only appears when transactions really commit, so the demonstration cannot
roll back like the other simulations. It gets its own table in a separate schema, and
never writes to operational data.
"""

from collections.abc import Sequence

from alembic import op


revision: str = "20261227_0011"
down_revision: str | None = "20261227_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("CREATE SCHEMA lab;")
    op.execute(
        """
        CREATE TABLE lab.on_call (
            analyst VARCHAR(40) PRIMARY KEY,
            on_call BOOLEAN NOT NULL
        );
        """
    )
    op.execute("GRANT USAGE ON SCHEMA lab TO cims_app;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON lab.on_call TO cims_app;")


def downgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("DROP TABLE lab.on_call;")
    op.execute("DROP SCHEMA lab;")
