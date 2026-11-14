"""add the featured flag to Project

Revision ID: add_project_featured
Revises: add_project_status_and_version
Create Date: 2026-11-14

A project can be featured.

``featured`` says that the author has put this project in the shortlist — the
handful of projects the site puts its hand up for. It is a flag rather than a
list: the shortlist is read from the projects themselves, so an administrator
sets it on a project page and the list follows, and there is no second copy of
the list to keep in step.

The shortlist is a presentation, not a ranking. It does not change where a
project sits in the directory, and it does not change whether the project is
published.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_project_featured"
down_revision = "add_project_status_and_version"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "featured",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade():
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_column("featured")
