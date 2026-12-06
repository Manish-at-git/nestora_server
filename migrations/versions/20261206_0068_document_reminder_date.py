"""Store a calendar reminder date for association documents.

Revision ID: 20261206_0068
Revises: 20261206_0067
"""

import sqlalchemy as sa
from alembic import op

revision = "20261206_0068"
down_revision = "20261206_0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("reminder_date", sa.Date(), nullable=True))
    op.execute(
        "UPDATE documents SET reminder_date = "
        "DATE_SUB(expiry_date, INTERVAL reminder_before_expiry_days DAY) "
        "WHERE expiry_date IS NOT NULL AND reminder_before_expiry_days >= 0"
    )


def downgrade() -> None:
    op.drop_column("documents", "reminder_date")
