"""Sessions, roles, permissions and row-level security"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ["departments", "room_categories", "rooms", "guests", "reservations", "payments"]


def upgrade():
    op.execute("""CREATE TABLE user_sessions (
        id uuid CONSTRAINT pk_user_sessions PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL CONSTRAINT fk_user_sessions_user_id REFERENCES users(id),
        token_hash varchar NOT NULL CONSTRAINT uq_user_sessions_token_hash UNIQUE,
        expires_at timestamptz NOT NULL, revoked_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("INSERT INTO roles (code) VALUES ('owner'),('manager'),('receptionist'),('housekeeping'),('accountant')")
    op.execute("INSERT INTO permissions (code) VALUES ('hotel.view'),('hotel.update'),('staff.manage'),('departments.manage')")
    op.execute("""INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE r.code = 'owner' OR p.code = 'hotel.view' OR (r.code = 'manager' AND p.code = 'departments.manage')""")
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotelos_app') THEN CREATE ROLE hotelos_app NOLOGIN; END IF;
    END $$""")
    op.execute("GRANT hotelos_app TO CURRENT_USER WITH SET TRUE")
    op.execute("GRANT USAGE ON SCHEMA public TO hotelos_app")
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO hotelos_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY one_hotel ON {table}
            USING (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)
            WITH CHECK (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)""")


def downgrade():
    for table in TABLES:
        op.execute(f"DROP POLICY one_hotel ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP TABLE user_sessions")
    op.execute("DELETE FROM role_permissions")
    op.execute("DELETE FROM permissions")
    op.execute("DELETE FROM roles")
