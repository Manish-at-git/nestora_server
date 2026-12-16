"""Convert deliveries.status from legacy ENUM to VARCHAR(30) for approval states.

Revision ID: 20261216_0074
Revises: 20261216_0073
"""

import sqlalchemy as sa
from alembic import op


revision = "20261216_0074"
down_revision = "20261216_0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "deliveries",
        "status",
        existing_type=sa.Enum(
            "Inside Premises",
            "Collected at Gate",
            "Completed",
            "Cancelled",
            name="deliveries_status_enum",
        ),
        type_=sa.String(length=30),
        nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "deliveries",
        "status",
        existing_type=sa.String(length=30),
        type_=sa.Enum(
            "Inside Premises",
            "Collected at Gate",
            "Completed",
            "Cancelled",
            name="deliveries_status_enum",
        ),
        nullable=False,
    )
