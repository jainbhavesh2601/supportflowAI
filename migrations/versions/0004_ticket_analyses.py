"""Add background ticket analysis records."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ticket_analyses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("tickets.id"), nullable=False),
        sa.Column("requested_by_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("ticket_title", sa.String(200), nullable=False),
        sa.Column("ticket_description", sa.Text(), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("category", sa.String(20)),
        sa.Column("priority", sa.String(20)),
        sa.Column("sentiment", sa.String(20)),
        sa.Column("summary", sa.Text()),
        sa.Column("error", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ticket_analyses_organization_id", "ticket_analyses", ["organization_id"])
    op.create_index("ix_ticket_analyses_ticket_id", "ticket_analyses", ["ticket_id"])


def downgrade():
    op.drop_table("ticket_analyses")
