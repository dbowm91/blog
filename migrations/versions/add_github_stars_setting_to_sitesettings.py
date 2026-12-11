"""add the GitHub stars switch to SiteSettings

Revision ID: add_github_stars_setting_to_sitesettings
Revises: add_site_skin_to_sitesettings
Create Date: 2026-12-11

A project carries the number of stars its repository has on GitHub. That
number was drawn on the project's card, on its own page and in the projects
table, and the table offered to be sorted by it. The switch turns the whole
of that off, and the switch is off to begin with: the counts are read from
GitHub, so they drift, and a count that is out of date is better left off
the page than shown.

The column is a boolean rather than a removed column, so the counts stay in
the database and can be brought back with one switch.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_github_stars_setting_to_sitesettings"
down_revision = "add_site_skin_to_sitesettings"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("site_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "show_github_stars",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade():
    with op.batch_alter_table("site_settings", schema=None) as batch_op:
        batch_op.drop_column("show_github_stars")
