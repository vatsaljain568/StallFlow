"""a zone has any number of general volunteers instead of one backup

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "zones",
        sa.Column("general_volunteer_ids", JSONB, server_default=sa.text("'[]'"), nullable=False),
    )
    # Today's backups become the first general volunteer, so nothing is lost.
    op.execute(
        "update zones set general_volunteer_ids = jsonb_build_array(backup_volunteer_id::text) "
        "where backup_volunteer_id is not null"
    )
    op.drop_column("zones", "backup_volunteer_id")


def downgrade() -> None:
    # Only the first general volunteer fits back into the single backup column.
    op.add_column("zones", sa.Column("backup_volunteer_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_zones_backup_volunteer_id"),
        "zones",
        "volunteers",
        ["backup_volunteer_id"],
        ["id"],
    )
    op.execute("update zones set backup_volunteer_id = (general_volunteer_ids ->> 0)::uuid")
    op.drop_column("zones", "general_volunteer_ids")
