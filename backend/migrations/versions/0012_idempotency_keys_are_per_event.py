"""idempotency keys are per event

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("uq_idempotency_records_actor_id"), "idempotency_records", type_="unique"
    )
    op.create_unique_constraint(
        op.f("uq_idempotency_records_actor_id"),
        "idempotency_records",
        ["actor_id", "event_id", "route", "key"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("uq_idempotency_records_actor_id"), "idempotency_records", type_="unique"
    )
    op.create_unique_constraint(
        op.f("uq_idempotency_records_actor_id"),
        "idempotency_records",
        ["actor_id", "route", "key"],
    )
