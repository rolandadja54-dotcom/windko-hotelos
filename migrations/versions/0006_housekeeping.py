"""Housekeeping tasks and notifications"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def common(table):
    return f"""id uuid CONSTRAINT pk_{table} PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id), hotel_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (organization_id, hotel_id) REFERENCES hotels(organization_id, id)"""


def upgrade():
    op.execute(f"""CREATE TABLE housekeeping_tasks ({common('housekeeping_tasks')},
        room_id uuid NOT NULL, assigned_to uuid REFERENCES users(id), created_by uuid NOT NULL REFERENCES users(id),
        status varchar NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','done')), note varchar,
        FOREIGN KEY (hotel_id, room_id) REFERENCES rooms(hotel_id, id))""")
    op.execute("CREATE UNIQUE INDEX one_unfinished_task ON housekeeping_tasks (room_id) WHERE status <> 'done'")
    op.execute(f"""CREATE TABLE notifications ({common('notifications')},
        user_id uuid NOT NULL REFERENCES users(id), message varchar NOT NULL, read_at timestamptz)""")
    for table in ["housekeeping_tasks", "notifications"]:
        op.execute(f"CREATE INDEX ix_{table}_hotel_id ON {table} (hotel_id)")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO hotelos_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY one_hotel ON {table}
            USING (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)
            WITH CHECK (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)""")
    for code, roles in {"housekeeping.manage": "'owner','manager','receptionist'",
                        "housekeeping.work": "'owner','manager','receptionist','housekeeping'"}.items():
        op.execute(f"INSERT INTO permissions (code) VALUES ('{code}')")
        op.execute(f"""INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id FROM roles r, permissions p WHERE p.code = '{code}' AND r.code IN ({roles})""")


def downgrade():
    op.execute("DROP TABLE housekeeping_tasks, notifications")
    op.execute("""DELETE FROM role_permissions WHERE permission_id IN
        (SELECT id FROM permissions WHERE code LIKE 'housekeeping.%')""")
    op.execute("DELETE FROM permissions WHERE code LIKE 'housekeeping.%'")
