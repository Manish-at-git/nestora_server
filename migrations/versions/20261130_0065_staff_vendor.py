"""Allow staff to be associated with a vendor."""

import sqlalchemy as sa
from alembic import op

revision = "20261130_0065"
down_revision = "20261129_0064"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("staff_members", sa.Column("vendor_id", sa.CHAR(36), nullable=True))
    op.create_index("ix_staff_members_vendor_id", "staff_members", ["vendor_id"])
    op.create_foreign_key("fk_staff_members_vendor_id", "staff_members", "vendors", ["vendor_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_staff_members_vendor_id", "staff_members", type_="foreignkey")
    op.drop_index("ix_staff_members_vendor_id", table_name="staff_members")
    op.drop_column("staff_members", "vendor_id")
