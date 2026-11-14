"""add the status and the version to Project

Revision ID: add_project_status_and_version
Revises: add_project_github_facts
Create Date: 2026-11-13

A project carries two more facts about itself.

``status`` says how settled the work is: ``stable``, ``beta``, ``alpha`` or
``experimental``. It is not the same thing as ``published`` — a project is
published the moment it is on the site — and it is not the same thing as
``archived``, which is the repository's own state. It is the author's word
for how far along the project is, and it is what the portfolio shows in place
of the old, meaningless "published" label.

``version`` is the release the project is on, when it has one. It comes from
the repository's latest release tag, and it is empty when the repository has
never cut a release — "if given" is the whole promise.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_project_status_and_version"
down_revision = "add_project_github_facts"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "status",
                sa.String(length=16),
                nullable=False,
                server_default="beta",
            )
        )
        batch_op.add_column(
            sa.Column(
                "version",
                sa.String(length=32),
                nullable=False,
                server_default="",
            )
        )


def downgrade():
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_column("version")
        batch_op.drop_column("status")
