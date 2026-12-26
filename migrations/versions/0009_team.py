"""Maintenance role and complaint work permission"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("INSERT INTO roles (code) VALUES ('maintenance')")
    op.execute("INSERT INTO permissions (code) VALUES ('complaints.work')")
    op.execute("""INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r, permissions p WHERE p.code = 'complaints.work'
        OR (r.code = 'maintenance' AND p.code IN ('hotel.view','complaints.create'))""")


def downgrade():
    op.execute("""DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE code = 'maintenance')
        OR permission_id IN (SELECT id FROM permissions WHERE code = 'complaints.work')""")
    op.execute("DELETE FROM permissions WHERE code = 'complaints.work'")
    op.execute("DELETE FROM roles WHERE code = 'maintenance'")
