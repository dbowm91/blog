"""add source config to project docs snapshots

Revision ID: add_project_docs_snapshot_source_config
Revises: add_newsletter_deliveries
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa

revision = "add_project_docs_snapshot_source_config"
down_revision = "add_newsletter_deliveries"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("project_docs_snapshots") as batch_op:
        batch_op.add_column(sa.Column("source_config", sa.String(64), nullable=True))


def downgrade():
    with op.batch_alter_table("project_docs_snapshots") as batch_op:
        batch_op.drop_column("source_config")
