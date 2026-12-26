"""add per-recipient newsletter delivery tracking

Revision ID: add_newsletter_deliveries
Revises: add_comment_rules_and_reasons
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa

revision = "add_newsletter_deliveries"
down_revision = "add_comment_rules_and_reasons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "newsletter_deliveries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "subscriber_id",
            sa.Integer,
            sa.ForeignKey("subscribers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "post_id", "subscriber_id", name="uq_newsletter_delivery_post_subscriber"
        ),
    )
    op.create_index(
        "ix_newsletter_deliveries_subscriber_id",
        "newsletter_deliveries",
        ["subscriber_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_newsletter_deliveries_subscriber_id", table_name="newsletter_deliveries")
    op.drop_table("newsletter_deliveries")
