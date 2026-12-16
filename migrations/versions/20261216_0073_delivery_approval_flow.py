"""Add approval-based delivery columns and resident delivery permissions.

Revision ID: 20261216_0073
Revises: 20261212_0072
"""

import uuid

import sqlalchemy as sa
from alembic import op


revision = "20261216_0073"
down_revision = "20261212_0072"
branch_labels = None
depends_on = None

RESIDENT_ROLE_CODES = ("homeowner", "tenant", "board_member", "committee_member")


def upgrade() -> None:
    op.add_column(
        "deliveries",
        sa.Column(
            "handling_preference",
            sa.String(length=30),
            nullable=False,
            server_default="Inside Premises",
        ),
    )
    op.alter_column(
        "deliveries",
        "check_in",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
        existing_server_default=sa.text("CURRENT_TIMESTAMP"),
        server_default=None,
    )

    bind = op.get_bind()

    delivery_parent_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='delivery' LIMIT 1")
    ).scalar()
    if delivery_parent_id is None:
        raise RuntimeError("Missing parent feature 'delivery'")

    approvals_feature_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='delivery_approvals' LIMIT 1")
    ).scalar()
    if approvals_feature_id is None:
        approvals_feature_id = str(uuid.uuid4())
        bind.execute(
            sa.text(
                "INSERT INTO features "
                "(id,code,name,description,route,icon,parent_id,order_index,is_system,is_active,is_deleted) "
                "VALUES (:id,'delivery_approvals','Delivery Approvals',"
                "'Approve or reject incoming gate deliveries for your unit',"
                "'/deliveries/approvals','PackageCheck',:parent_id,3,1,1,0)"
            ),
            {"id": approvals_feature_id, "parent_id": delivery_parent_id},
        )
    else:
        bind.execute(
            sa.text(
                "UPDATE features SET name='Delivery Approvals',"
                "description='Approve or reject incoming gate deliveries for your unit',"
                "route='/deliveries/approvals',icon='PackageCheck',parent_id=:parent_id,"
                "order_index=3,is_active=1,is_deleted=0 WHERE id=:id"
            ),
            {"id": approvals_feature_id, "parent_id": delivery_parent_id},
        )

    history_feature_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='delivery_history' LIMIT 1")
    ).scalar()
    if history_feature_id is None:
        raise RuntimeError("Missing feature 'delivery_history'")

    resident_features = (
        (delivery_parent_id, 12, 1, 0, 0),
        (approvals_feature_id, 1, 1, 0, 1),
        (history_feature_id, 2, 1, 0, 0),
    )

    for role_code in RESIDENT_ROLE_CODES:
        role_id = bind.execute(
            sa.text("SELECT id FROM roles WHERE code=:code AND is_deleted=0 LIMIT 1"),
            {"code": role_code},
        ).scalar()
        if role_id is None:
            continue
        for feature_id, sidebar_order, can_view, can_create, can_update in resident_features:
            perm_id = bind.execute(
                sa.text(
                    "SELECT id FROM role_feature_permissions "
                    "WHERE role_id=:role_id AND feature_id=:feature_id LIMIT 1"
                ),
                {"role_id": role_id, "feature_id": feature_id},
            ).scalar()
            if perm_id is None:
                bind.execute(
                    sa.text(
                        "INSERT INTO role_feature_permissions "
                        "(id,role_id,feature_id,can_view,can_create,can_update,can_delete,sidebar_order,is_deleted) "
                        "VALUES (:id,:role_id,:feature_id,:can_view,:can_create,:can_update,0,:sidebar_order,0)"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "role_id": role_id,
                        "feature_id": feature_id,
                        "can_view": can_view,
                        "can_create": can_create,
                        "can_update": can_update,
                        "sidebar_order": sidebar_order,
                    },
                )
            else:
                bind.execute(
                    sa.text(
                        "UPDATE role_feature_permissions SET can_view=:can_view,"
                        "can_create=:can_create,can_update=:can_update,can_delete=0,"
                        "sidebar_order=:sidebar_order,is_deleted=0 WHERE id=:id"
                    ),
                    {
                        "id": perm_id,
                        "can_view": can_view,
                        "can_create": can_create,
                        "can_update": can_update,
                        "sidebar_order": sidebar_order,
                    },
                )

    # Ensure subscription plans that include delivery or pre_approved_visitors also include delivery_approvals.
    plan_ids = bind.execute(
        sa.text(
            "SELECT DISTINCT spf.plan_id FROM subscription_plan_features spf "
            "JOIN features f ON f.id=spf.feature_id "
            "WHERE f.code IN ('delivery','pre_approved_visitors') AND spf.is_deleted=0"
        )
    ).scalars().all()
    for plan_id in plan_ids:
        for feature_id in (delivery_parent_id, approvals_feature_id, history_feature_id):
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
    op.alter_column(
        "deliveries",
        "check_in",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
    )
    op.drop_column("deliveries", "handling_preference")
