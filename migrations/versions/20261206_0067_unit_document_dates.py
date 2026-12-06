"""Add unit-document dates and reminder delivery tracking.

Revision ID: 20261206_0067
Revises: 20261130_0066
"""

import sqlalchemy as sa
from alembic import op

revision = "20261206_0067"
down_revision = "20261130_0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("issue_date", "validity_date", "reminder_date"):
        op.add_column("unit_documents", sa.Column(name, sa.Date(), nullable=True))
    op.create_index("ix_unit_document_reminder_date", "unit_documents", ["reminder_date"])
    op.create_table(
        "unit_document_reminder_deliveries",
        sa.Column("id", sa.CHAR(36), primary_key=True),
        sa.Column("unit_document_id", sa.CHAR(36), nullable=False),
        sa.Column("account_id", sa.CHAR(36), nullable=False),
        sa.Column("reminder_date", sa.Date(), nullable=False),
        sa.Column("notification_id", sa.CHAR(36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["unit_document_id"], ["unit_documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.account_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["notification_id"], ["notifications.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("unit_document_id", "account_id", "reminder_date", name="uq_unit_document_reminder_delivery"),
    )


def downgrade() -> None:
    op.drop_table("unit_document_reminder_deliveries")
    op.drop_index("ix_unit_document_reminder_date", table_name="unit_documents")
    for name in ("reminder_date", "validity_date", "issue_date"):
        op.drop_column("unit_documents", name)
