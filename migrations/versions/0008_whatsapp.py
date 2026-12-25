"""WhatsApp channels, FAQs, conversations and messages"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TABLES = {
    "whatsapp_channels": "phone_number_id varchar NOT NULL UNIQUE",
    "faqs": "keywords varchar NOT NULL, answer varchar NOT NULL",
    "conversations": """phone varchar NOT NULL, state jsonb NOT NULL DEFAULT '{}',
        needs_human boolean NOT NULL DEFAULT false, UNIQUE (hotel_id, phone), UNIQUE (hotel_id, id)""",
    "messages": """conversation_id uuid NOT NULL, direction varchar NOT NULL, body varchar NOT NULL,
        provider_id varchar UNIQUE, FOREIGN KEY (hotel_id, conversation_id) REFERENCES conversations(hotel_id, id)""",
}


def upgrade():
    for table, columns in TABLES.items():
        op.execute(f"""CREATE TABLE {table} (
            id uuid CONSTRAINT pk_{table} PRIMARY KEY DEFAULT gen_random_uuid(),
            organization_id uuid NOT NULL REFERENCES organizations(id), hotel_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(), updated_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (organization_id, hotel_id) REFERENCES hotels(organization_id, id), {columns})""")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO hotelos_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY one_hotel ON {table}
            USING (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)
            WITH CHECK (hotel_id = NULLIF(current_setting('app.hotel_id', true), '')::uuid)""")
    op.execute("INSERT INTO permissions (code) VALUES ('whatsapp.manage')")
    op.execute("""INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r, permissions p
        WHERE p.code = 'whatsapp.manage' AND r.code IN ('owner','manager','receptionist')""")


def downgrade():
    op.execute("DROP TABLE messages, conversations, faqs, whatsapp_channels")
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'whatsapp.manage')")
    op.execute("DELETE FROM permissions WHERE code = 'whatsapp.manage'")
