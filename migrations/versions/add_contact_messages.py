"""add the contact_messages table

Revision ID: add_contact_messages
Revises: add_project_featured
Create Date: 2026-11-14

The contact form keeps what it receives.

A message is stored before it is notified, so a message that arrives while the
mail server is down is still a message the author can read. The table is the
inbox; the email is the notification.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_contact_messages"
down_revision = "add_project_featured"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "contact_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("topic", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_contact_messages_is_read_created",
        "contact_messages",
        ["is_read", "created_at"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_contact_messages_is_read_created", table_name="contact_messages")
    op.drop_table("contact_messages")
