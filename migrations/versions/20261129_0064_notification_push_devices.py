"""Store account-scoped Expo push targets for mobile notification delivery."""

import sqlalchemy as sa
from alembic import op

revision = "20261129_0064"
down_revision = "20261116_0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_push_devices",
        sa.Column("token_hash", sa.CHAR(64), primary_key=True),
        sa.Column("push_token", sa.String(255), nullable=False),
        sa.Column("account_id", sa.CHAR(36), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("sound_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.account_id"],
            name="fk_notification_push_devices_account", ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_notification_push_devices_account_active",
        "notification_push_devices",
        ["account_id", "is_active"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_push_devices_account_active",
        table_name="notification_push_devices",
    )
    op.drop_table("notification_push_devices")
