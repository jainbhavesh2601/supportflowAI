"""Distinguish automated recovery events from administrator actions."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("job_recoveries") as batch:
        batch.alter_column("requested_by_id", existing_type=sa.String(36), nullable=True)
        batch.add_column(
            sa.Column("trigger", sa.String(20), nullable=False, server_default="manual")
        )


def downgrade():
    raise RuntimeError(
        "Downgrade would discard automatic recovery history; migrate explicitly first"
    )
