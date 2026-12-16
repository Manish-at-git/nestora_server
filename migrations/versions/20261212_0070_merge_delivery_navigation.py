"""Make Active Deliveries the list and creation entry point.

Revision ID: 20261212_0070
Revises: 20261212_0069
"""

import sqlalchemy as sa
from alembic import op


revision = "20261212_0070"
down_revision = "20261212_0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    role_id = bind.execute(
        sa.text("SELECT id FROM roles WHERE code='security' AND is_deleted=0 LIMIT 1")
    ).scalar()
    if role_id is None:
        raise RuntimeError("Security role is required for delivery navigation")

    for code, sidebar_order, can_view, can_create, can_update in (
        ("new_delivery", 0, 0, 0, 0),
        ("active_deliveries", 1, 1, 1, 1),
        ("delivery_history", 2, 1, 0, 0),
    ):
        feature_id = bind.execute(
            sa.text("SELECT id FROM features WHERE code=:code LIMIT 1"),
            {"code": code},
        ).scalar()
        if feature_id is None:
            raise RuntimeError(f"Missing delivery feature: {code}")
        result = bind.execute(
            sa.text(
                "UPDATE role_feature_permissions SET sidebar_order=:sidebar_order, "
                "can_view=:can_view,can_create=:can_create,can_update=:can_update "
                "WHERE role_id=:role_id AND feature_id=:feature_id AND is_deleted=0"
            ),
            {
                "sidebar_order": sidebar_order,
                "can_view": can_view,
                "can_create": can_create,
                "can_update": can_update,
                "role_id": role_id,
                "feature_id": feature_id,
            },
        )
        if result.rowcount != 1:
            raise RuntimeError(f"Missing Security permission for {code}")


def downgrade() -> None:
    raise RuntimeError("Delivery navigation permissions require a reviewed, data-preserving downgrade.")
