"""Group gate delivery and staff features and grant Security access.

Revision ID: 20261212_0069
Revises: 20261206_0068
"""

import uuid

import sqlalchemy as sa
from alembic import op


revision = "20261212_0069"
down_revision = "20261206_0068"
branch_labels = None
depends_on = None


FEATURES = (
    # code, display name, route, icon, parent code, order, CRUD for Security
    ("delivery", "Delivery", "/deliveries", "Package", None, 12, (1, 0, 0, 0)),
    ("new_delivery", "New Delivery", "/deliveries/new", "PackagePlus", "delivery", 1, (1, 1, 0, 0)),
    ("active_deliveries", "Active Deliveries", "/deliveries/active", "PackageCheck", "delivery", 2, (1, 0, 1, 0)),
    ("delivery_history", "Delivery History", "/deliveries/history", "History", "delivery", 3, (1, 0, 0, 0)),
    ("search_verify", "Vehicle Search", "/vehicles/search", "Car", None, 13, (1, 0, 0, 0)),
    ("staff_entry", "Staff Entry", "/staff/active", "IdCard", None, 14, (1, 0, 1, 0)),
    ("active_inside", "Active Inside", "/staff/active", "UserCheck", "staff_entry", 1, (1, 0, 1, 0)),
)


def upgrade() -> None:
    bind = op.get_bind()
    security_role_id = bind.execute(
        sa.text("SELECT id FROM roles WHERE code='security' AND is_deleted=0 LIMIT 1")
    ).scalar()

    for code, name, route, icon, _parent, order, _rights in FEATURES:
        feature_id = bind.execute(
            sa.text("SELECT id FROM features WHERE code=:code LIMIT 1"),
            {"code": code},
        ).scalar()
        if feature_id is None:
            feature_id = str(uuid.uuid4())
            bind.execute(
                sa.text(
                    "INSERT INTO features (id,code,name,description,route,icon,order_index,is_system,is_active,is_deleted) "
                    "VALUES (:id,:code,:name,:description,:route,:icon,:order,1,1,0)"
                ),
                {"id": feature_id, "code": code, "name": name, "description": name, "route": route, "icon": icon, "order": order},
            )
        else:
            bind.execute(
                sa.text(
                    "UPDATE features SET code=:code,name=:name,route=:route,icon=:icon,order_index=:order,"
                    "is_active=1,is_deleted=0 WHERE id=:id"
                ),
                {"id": feature_id, "code": code, "name": name, "route": route, "icon": icon, "order": order},
            )

    feature_ids = {
        code: bind.execute(sa.text("SELECT id FROM features WHERE code=:code"), {"code": code}).scalar()
        for code, *_ in FEATURES
    }
    for code, _name, _route, _icon, parent_code, order, rights in FEATURES:
        feature_id = feature_ids[code]
        bind.execute(
            sa.text("UPDATE features SET parent_id=:parent_id WHERE id=:id"),
            {"parent_id": feature_ids[parent_code] if parent_code else None, "id": feature_id},
        )
        if security_role_id is None:
            continue
        permission_id = bind.execute(
            sa.text("SELECT id FROM role_feature_permissions WHERE role_id=:role_id AND feature_id=:feature_id LIMIT 1"),
            {"role_id": security_role_id, "feature_id": feature_id},
        ).scalar()
        values = {
            "id": permission_id or str(uuid.uuid4()),
            "role_id": security_role_id,
            "feature_id": feature_id,
            "can_view": rights[0],
            "can_create": rights[1],
            "can_update": rights[2],
            "can_delete": rights[3],
            "sidebar_order": order,
        }
        if permission_id:
            bind.execute(
                sa.text(
                    "UPDATE role_feature_permissions SET can_view=:can_view,can_create=:can_create,"
                    "can_update=:can_update,can_delete=:can_delete,sidebar_order=:sidebar_order,is_deleted=0 "
                    "WHERE id=:id"
                ),
                values,
            )
        else:
            bind.execute(
                sa.text(
                    "INSERT INTO role_feature_permissions "
                    "(id,role_id,feature_id,can_view,can_create,can_update,can_delete,sidebar_order,is_deleted) "
                    "VALUES (:id,:role_id,:feature_id,:can_view,:can_create,:can_update,:can_delete,:sidebar_order,0)"
                ),
                values,
            )

    if security_role_id:
        # The old Vehicles item would duplicate Vehicle Search in Security's menu.
        bind.execute(
            sa.text(
                "UPDATE role_feature_permissions SET sidebar_order=0 "
                "WHERE role_id=:role_id AND feature_id IN "
                "(SELECT id FROM features WHERE code IN ('vehicles','blocked_staff','today_s_attendance'))"
            ),
            {"role_id": security_role_id},
        )


def downgrade() -> None:
    raise RuntimeError("Security navigation permissions require a reviewed, data-preserving downgrade.")
