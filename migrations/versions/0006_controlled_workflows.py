"""Add reviewable support workflows and their audit events."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "support_workflows",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("requested_by_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("ticket_title", sa.String(200), nullable=False),
        sa.Column("ticket_description", sa.Text(), nullable=False),
        sa.Column("answer_model", sa.String(255), nullable=False),
        sa.Column("embedding_model", sa.String(255), nullable=False),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=False),
        sa.Column("escalate_high_priority", sa.Boolean(), nullable=False),
        sa.Column("escalate_negative_sentiment", sa.Boolean(), nullable=False),
        sa.Column("escalated", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("analysis", sa.JSON()),
        sa.Column("escalation_reasons", sa.JSON()),
        sa.Column("generated_answer", sa.Text()),
        sa.Column("citations", sa.JSON()),
        sa.Column("reviewed_answer", sa.Text()),
        sa.Column("review_reason", sa.Text()),
        sa.Column("reviewed_by_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_support_workflows_organization_id", "support_workflows", ["organization_id"]
    )
    op.create_index("ix_support_workflows_ticket_id", "support_workflows", ["ticket_id"])
    op.create_table(
        "workflow_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column(
            "workflow_id", sa.String(36), sa.ForeignKey("support_workflows.id"), nullable=False
        ),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id")),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_workflow_events_organization_id", "workflow_events", ["organization_id"])
    op.create_index("ix_workflow_events_workflow_id", "workflow_events", ["workflow_id"])


def downgrade():
    raise RuntimeError("Downgrade would discard workflow history; migrate data explicitly first")
