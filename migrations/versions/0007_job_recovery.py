"""Add job attempt fencing and administrator recovery records."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("documents", "ticket_analyses", "support_workflows"):
        op.add_column(table, sa.Column("queued_at", sa.DateTime(timezone=True)))
        op.add_column(table, sa.Column("processing_started_at", sa.DateTime(timezone=True)))
        op.add_column(table, sa.Column("active_attempt_id", sa.String(36)))
    op.create_table(
        "job_recoveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column("requested_by_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("previous_status", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_recoveries_organization_id", "job_recoveries", ["organization_id"])
    op.create_index("ix_job_recoveries_job_id", "job_recoveries", ["job_id"])


def downgrade():
    raise RuntimeError("Downgrade would discard recovery history; migrate data explicitly first")
