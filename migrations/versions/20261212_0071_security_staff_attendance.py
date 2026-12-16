"""Add Security's Staff Attendance subfeature.

Revision ID: 20261212_0071
Revises: 20261212_0070
"""

import uuid

import sqlalchemy as sa
from alembic import op


revision = "20261212_0071"
down_revision = "20261212_0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    security_role_id = bind.execute(
        sa.text("SELECT id FROM roles WHERE code='security' AND is_deleted=0 LIMIT 1")
    ).scalar()
    staff_entry_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='staff_entry' AND is_deleted=0 LIMIT 1")
    ).scalar()
    active_staff_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='active_inside' AND is_deleted=0 LIMIT 1")
    ).scalar()
    if not security_role_id or not staff_entry_id or not active_staff_id:
        raise RuntimeError("Security Staff Entry permissions must exist before this migration")

    bind.execute(
        sa.text("UPDATE features SET name='Active Staff' WHERE id=:id"),
        {"id": active_staff_id},
    )

    attendance_id = bind.execute(
        sa.text("SELECT id FROM features WHERE code='staff_attendance' LIMIT 1")
    ).scalar()
    if attendance_id is None:
        attendance_id = str(uuid.uuid4())
        bind.execute(
            sa.text(
                "INSERT INTO features "
                "(id,code,name,description,route,icon,parent_id,order_index,is_system,is_active,is_deleted) "
                "VALUES (:id,'staff_attendance','Staff Attendance','Staff check-in and check-out history',"
                "'/staff/attendance','CalendarDays',:parent_id,2,1,1,0)"
            ),
            {"id": attendance_id, "parent_id": staff_entry_id},
        )
    else:
        bind.execute(
            sa.text(
                "UPDATE features SET name='Staff Attendance',route='/staff/attendance',"
                "icon='CalendarDays',parent_id=:parent_id,order_index=2,is_active=1,is_deleted=0 "
                "WHERE id=:id"
            ),
            {"id": attendance_id, "parent_id": staff_entry_id},
        )

    permission_id = bind.execute(
        sa.text(
            "SELECT id FROM role_feature_permissions "
            "WHERE role_id=:role_id AND feature_id=:feature_id LIMIT 1"
        ),
        {"role_id": security_role_id, "feature_id": attendance_id},
    ).scalar()
    if permission_id is None:
        bind.execute(
            sa.text(
                "INSERT INTO role_feature_permissions "
                "(id,role_id,feature_id,can_view,can_create,can_update,can_delete,sidebar_order,is_deleted) "
                "VALUES (:id,:role_id,:feature_id,1,0,0,0,2,0)"
            ),
            {"id": str(uuid.uuid4()), "role_id": security_role_id, "feature_id": attendance_id},
        )
    else:
        bind.execute(
            sa.text(
                "UPDATE role_feature_permissions SET can_view=1,can_create=0,can_update=0,"
                "can_delete=0,sidebar_order=2,is_deleted=0 WHERE id=:id"
            ),
            {"id": permission_id},
        )


def downgrade() -> None:
    raise RuntimeError("Security Staff Attendance permissions require a reviewed downgrade.")
