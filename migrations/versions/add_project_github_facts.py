"""add the GitHub facts to Project

Revision ID: add_project_github_facts
Revises: add_site_layout_to_sitesettings
Create Date: 2026-11-13

A project on this site is a real repository, and a repository carries facts
that are worth stating plainly: what it is written in, how many people have
starred it, which licence it ships under, which topics it belongs to, and
whether it has been retired.

Those facts change over time and they are not part of the prose, so they
live in their own columns rather than in the Markdown body or in a bag of
metadata. ``category`` is the semantic grouping the portfolio page presents
the work by — the landing layout is a presentation choice, the category is
not.

``archived`` exists so a retired repository can say so. A project that has
been archived upstream is still a project; it just is not active work, and
the portfolio should not pretend otherwise.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_project_github_facts"
down_revision = "add_site_layout_to_sitesettings"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "category",
                sa.String(length=64),
                nullable=False,
                server_default="",
            )
        )
        batch_op.add_column(
            sa.Column(
                "language",
                sa.String(length=64),
                nullable=False,
                server_default="",
            )
        )
        batch_op.add_column(
            sa.Column(
                "github_stars",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "topics",
                sa.JSON(),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "license",
                sa.String(length=64),
                nullable=False,
                server_default="",
            )
        )
        batch_op.add_column(
            sa.Column(
                "archived",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade():
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_column("archived")
        batch_op.drop_column("license")
        batch_op.drop_column("topics")
        batch_op.drop_column("github_stars")
        batch_op.drop_column("language")
        batch_op.drop_column("category")
