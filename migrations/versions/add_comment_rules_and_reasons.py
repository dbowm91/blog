"""Add comment moderation rules and the reason a comment was held.

Revision ID: add_comment_rules_and_reasons
Revises: add_github_stars_setting_to_sitesettings
Create Date: 2026-12-12
"""

from alembic import op
import sqlalchemy as sa

revision = "add_comment_rules_and_reasons"
down_revision = "add_github_stars_setting_to_sitesettings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "comment_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("pattern", sa.String(200), nullable=False),
        sa.Column("action", sa.String(16), nullable=False, server_default="hold"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="1"),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_comment_rules_enabled", "comment_rules", ["enabled"], unique=False)
    op.add_column("comments", sa.Column("moderation_reason", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("comments", "moderation_reason")
    op.drop_index("ix_comment_rules_enabled", table_name="comment_rules")
    op.drop_table("comment_rules")
