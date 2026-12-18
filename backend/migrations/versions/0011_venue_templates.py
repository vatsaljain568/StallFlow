"""venue templates

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "venue_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("width_m", sa.Numeric(precision=8, scale=2, asdecimal=False), nullable=False),
        sa.Column("height_m", sa.Numeric(precision=8, scale=2, asdecimal=False), nullable=False),
        sa.Column(
            "grid_increment_m", sa.Numeric(precision=8, scale=2, asdecimal=False), nullable=True
        ),
        sa.Column("geometry", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_venue_templates_owner_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_venue_templates")),
    )
    op.create_index(
        op.f("ix_venue_templates_owner_id"), "venue_templates", ["owner_id"], unique=False
    )
    op.create_index(
        "uq_venue_templates_owner_name",
        "venue_templates",
        ["owner_id", sa.literal_column("lower(name)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_venue_templates_owner_name", table_name="venue_templates")
    op.drop_index(op.f("ix_venue_templates_owner_id"), table_name="venue_templates")
    op.drop_table("venue_templates")
