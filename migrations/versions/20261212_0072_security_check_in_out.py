"""Add Security's combined check-in and check-out view.

Revision ID: 20261212_0072
Revises: 20261212_0071
"""

import uuid

import sqlalchemy as sa
from alembic import op


revision = "20261212_0072"
down_revision = "20261212_0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    security_role_id = bind.execute(
        sa.text("SELECT id FROM roles WHERE code='security' AND is_deleted=0 LIMIT 1")
    ).scalar()
    if not security_role_id:
        raise RuntimeError("The Security role must exist before adding the gate movement feature")

    feature_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='check_in_out' LIMIT 1")
    ).scalar()
    if feature_id is None:
        feature_id = str(uuid.uuid4())
        bind.execute(
            sa.text(
                "INSERT INTO features "
                "(id,code,name,description,route,icon,parent_id,order_index,is_system,is_active,is_deleted) "
                "VALUES (:id,'check_in_out','Check in & Check out',"
                "'Combined visitor, delivery, and staff gate activity',"
                "'/check-in-out','ArrowLeftRight',NULL,15,1,1,0)"
            ),
            {"id": feature_id},
        )
    else:
        bind.execute(
            sa.text(
                "UPDATE features SET name='Check in & Check out',"
                "description='Combined visitor, delivery, and staff gate activity',"
                "route='/check-in-out',icon='ArrowLeftRight',parent_id=NULL,"
                "order_index=15,is_active=1,is_deleted=0 WHERE id=:id"
            ),
            {"id": feature_id},
        )

    permission_id = bind.execute(
        sa.text(
            "SELECT id FROM role_feature_permissions "
            "WHERE role_id=:role_id AND feature_id=:feature_id LIMIT 1"
        ),
        {"role_id": security_role_id, "feature_id": feature_id},
    ).scalar()
    if permission_id is None:
        bind.execute(
            sa.text(
                "INSERT INTO role_feature_permissions "
                "(id,role_id,feature_id,can_view,can_create,can_update,can_delete,sidebar_order,is_deleted) "
                "VALUES (:id,:role_id,:feature_id,1,0,0,0,15,0)"
            ),
            {"id": str(uuid.uuid4()), "role_id": security_role_id, "feature_id": feature_id},
        )
    else:
        bind.execute(
            sa.text(
                "UPDATE role_feature_permissions SET can_view=1,can_create=0,can_update=0,"
                "can_delete=0,sidebar_order=15,is_deleted=0 WHERE id=:id"
            ),
            {"id": permission_id},
        )

    # Offer this gate view in plans that already include Security's visitor console.
    plan_ids = bind.execute(
        sa.text(
            "SELECT DISTINCT spf.plan_id FROM subscription_plan_features spf "
            "JOIN features f ON f.id=spf.feature_id "
            "WHERE f.code='gate_console' AND spf.is_deleted=0"
        )
    ).scalars().all()
    for plan_id in plan_ids:
        assignment_id = bind.execute(
            sa.text(
                "SELECT id FROM subscription_plan_features "
                "WHERE plan_id=:plan_id AND feature_id=:feature_id LIMIT 1"
            ),
            {"plan_id": plan_id, "feature_id": feature_id},
        ).scalar()
        if assignment_id is None:
            bind.execute(
                sa.text(
                    "INSERT INTO subscription_plan_features (id,plan_id,feature_id,is_deleted) "
                    "VALUES (:id,:plan_id,:feature_id,0)"
                ),
                {"id": str(uuid.uuid4()), "plan_id": plan_id, "feature_id": feature_id},
            )
        else:
            bind.execute(
                sa.text("UPDATE subscription_plan_features SET is_deleted=0 WHERE id=:id"),
                {"id": assignment_id},
            )


def downgrade() -> None:
    raise RuntimeError("Security Check in & Check out permissions require a reviewed downgrade.")
