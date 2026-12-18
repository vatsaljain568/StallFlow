"""check in codes

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "check_in_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["event_id"], ["events.id"], name=op.f("fk_check_in_codes_event_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["vendor_id"],
            ["vendors.id"],
            name=op.f("fk_check_in_codes_vendor_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_check_in_codes")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_check_in_codes_token_hash")),
    )
    op.create_index(
        op.f("ix_check_in_codes_event_id"), "check_in_codes", ["event_id"], unique=False
    )
    op.create_index(
        op.f("ix_check_in_codes_vendor_id"), "check_in_codes", ["vendor_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_check_in_codes_vendor_id"), table_name="check_in_codes")
    op.drop_index(op.f("ix_check_in_codes_event_id"), table_name="check_in_codes")
    op.drop_table("check_in_codes")
