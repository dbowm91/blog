"""add the site skin setting to SiteSettings

Revision ID: add_site_skin_to_sitesettings
Revises: add_contact_messages
Create Date: 2026-11-16

The shell wears two skins. ``glass`` is the one it has worn since the shell
was built: panes of frosted glass over a lit ground, hairline edges, rounded
corners and motion that eases. ``pixel`` is the other: hard edges, opaque
panes, block shadows, cut corners, sprite icons and motion that steps.

The column carries the choice rather than a boolean, so a third skin can be
added without another migration. The server default is ``glass``, which is
the skin an existing installation keeps.

The skin dresses the shell. The classic layout keeps its own chrome, and the
setting is inert while the classic layout is the one being worn.
"""

from alembic import op
import sqlalchemy as sa

revision = "add_site_skin_to_sitesettings"
down_revision = "add_contact_messages"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("site_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "site_skin",
                sa.String(length=16),
                nullable=False,
                server_default="glass",
            )
        )


def downgrade():
    with op.batch_alter_table("site_settings", schema=None) as batch_op:
        batch_op.drop_column("site_skin")
