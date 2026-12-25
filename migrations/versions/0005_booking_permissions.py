"""Permissions for rooms, reservations and payments"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

GRANTS = {
    "rooms.manage": "'owner','manager'",
    "rooms.status": "'owner','manager','receptionist','housekeeping'",
    "reservations.manage": "'owner','manager','receptionist'",
    "payments.record": "'owner','manager','receptionist','accountant'",
    "payments.verify": "'owner','manager','accountant'",
}


def upgrade():
    for code, roles in GRANTS.items():
        op.execute(f"INSERT INTO permissions (code) VALUES ('{code}')")
        op.execute(f"""INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id FROM roles r, permissions p WHERE p.code = '{code}' AND r.code IN ({roles})""")


def downgrade():
    for code in GRANTS:
        op.execute(f"DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = '{code}')")
        op.execute(f"DELETE FROM permissions WHERE code = '{code}'")
