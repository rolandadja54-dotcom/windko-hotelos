"""Complaints, payment verification time, report permissions"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

GRANTS = {"complaints.create": "'owner','manager','receptionist','housekeeping','accountant'",
          "complaints.manage": "'owner','manager','receptionist'",
          "reports.view": "'owner','manager','accountant'"}


def upgrade():
    op.execute("ALTER TABLE payments ADD COLUMN verified_at timestamptz")
    op.execute("UPDATE payments SET verified_at = updated_at WHERE status = 'verified'")
    op.execute("""CREATE TABLE complaints (
        id uuid CONSTRAINT pk_complaints PRIMARY KEY DEFAULT gen_random_uuid(),
        organization_id uuid NOT NULL REFERENCES organizations(id), hotel_id uuid NOT NULL,
        guest_id uuid, room_id uuid, category varchar NOT NULL,
        priority varchar NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
        description varchar NOT NULL,
        status varchar NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')),
        assigned_to uuid REFERENCES users(id), resolution varchar,
        created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (organization_id, hotel_id) REFERENCES hotels(organization_id, id),
        FOREIGN KEY (hotel_id, guest_id) REFERENCES guests(hotel_id, id),
        FOREIGN KEY (hotel_id, room_id) REFERENCES rooms(hotel_id, id))""")
    op.execute("CREATE INDEX ix_complaints_hotel_id ON complaints (hotel_id)")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON complaints TO hotelos_app")
    op.execute("ALTER TABLE complaints ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY one_hotel ON complaints
        USING (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)
        WITH CHECK (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)""")
    for code, roles in GRANTS.items():
        op.execute(f"INSERT INTO permissions (code) VALUES ('{code}')")
        op.execute(f"""INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, p.id FROM roles r, permissions p WHERE p.code = '{code}' AND r.code IN ({roles})""")


def downgrade():
    op.execute("DROP TABLE complaints")
    op.execute("ALTER TABLE payments DROP COLUMN verified_at")
    for code in GRANTS:
        op.execute(f"DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = '{code}')")
        op.execute(f"DELETE FROM permissions WHERE code = '{code}'")
