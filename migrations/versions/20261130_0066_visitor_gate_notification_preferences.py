"""Store each resident's visitor gate notification choice."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0066"
down_revision = "20261130_0065"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "visitor_gate_notification_preferences",
        sa.Column("account_id", sa.CHAR(36), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.account_id"],
            name="fk_visitor_gate_notification_preferences_account", ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("visitor_gate_notification_preferences")
