"""add the site layout setting to SiteSettings

Revision ID: add_site_layout_to_sitesettings
Revises: default_blueprint_grid_backdrop
Create Date: 2026-11-12

The site gained a second chrome. ``classic`` keeps the blog's own navbar,
content column and footer. ``shell`` frames the public pages the way an
engineering workspace does: a topbar, a toolbar, a tree navigator on the
left, a properties panel on the right and a status bar along the bottom.

The column carries the choice rather than a boolean, so a third layout can
be added without another migration. The server default is ``classic``, which
is the layout an existing installation keeps.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_site_layout_to_sitesettings"
down_revision = "default_blueprint_grid_backdrop"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("site_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "site_layout",
                sa.String(length=16),
                nullable=False,
                server_default="classic",
            )
        )


def downgrade():
    with op.batch_alter_table("site_settings", schema=None) as batch_op:
        batch_op.drop_column("site_layout")
