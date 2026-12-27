"""Add Nomic embedding storage while retaining existing vectors."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("document_chunks") as batch:
        batch.alter_column(
            "embedding", existing_type=Vector(1536).with_variant(sa.JSON(), "sqlite"), nullable=True
        )
        batch.add_column(
            sa.Column("embedding_768", Vector(768).with_variant(sa.JSON(), "sqlite"), nullable=True)
        )
        batch.add_column(sa.Column("embedding_model", sa.String(255), nullable=True))


def downgrade():
    raise RuntimeError("Downgrade would discard Nomic vectors; migrate data explicitly first")
