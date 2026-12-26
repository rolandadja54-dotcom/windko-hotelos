"""Sign-up requests, hotel code, complaint identification and history"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE hotels ADD COLUMN join_code varchar NOT NULL UNIQUE
        DEFAULT upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 8))""")
    op.execute("""CREATE TABLE join_requests (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), hotel_id uuid NOT NULL REFERENCES hotels(id),
        user_id uuid NOT NULL REFERENCES users(id), phone varchar NOT NULL, role varchar NOT NULL,
        status varchar NOT NULL DEFAULT 'pending', decided_by uuid REFERENCES users(id),
        created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (hotel_id, user_id))""")
    op.execute("""ALTER TABLE complaints ADD COLUMN room_label varchar, ADD COLUMN reporter_name varchar,
        ADD COLUMN reporter_phone varchar, ADD COLUMN resolved_at timestamptz,
        ADD COLUMN resolved_by uuid REFERENCES users(id)""")
    # Remember who was in the room at the time of the complaint
    op.execute("""CREATE FUNCTION complaint_details() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.room_id IS NULL AND NEW.guest_id IS NOT NULL THEN
            SELECT room_id INTO NEW.room_id FROM reservations
            WHERE guest_id = NEW.guest_id AND status = 'checked_in' LIMIT 1;
        END IF;
        IF NEW.guest_id IS NULL AND NEW.room_id IS NOT NULL THEN
            SELECT guest_id INTO NEW.guest_id FROM reservations
            WHERE room_id = NEW.room_id AND status = 'checked_in' LIMIT 1;
        END IF;
        SELECT number INTO NEW.room_label FROM rooms WHERE id = NEW.room_id;
        SELECT full_name, phone INTO NEW.reporter_name, NEW.reporter_phone FROM guests WHERE id = NEW.guest_id;
        RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER complaint_details BEFORE INSERT ON complaints
        FOR EACH ROW EXECUTE FUNCTION complaint_details()""")
    op.execute("""CREATE FUNCTION complaint_done() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF NEW.status = 'resolved' AND OLD.status <> 'resolved' THEN NEW.resolved_at = now(); END IF;
        IF NEW.status <> 'resolved' THEN NEW.resolved_at = NULL; NEW.resolved_by = NULL; END IF;
        RETURN NEW;
    END $$""")
    op.execute("""CREATE TRIGGER complaint_done BEFORE UPDATE ON complaints
        FOR EACH ROW EXECUTE FUNCTION complaint_done()""")
    op.execute("""UPDATE complaints c SET room_label = (SELECT number FROM rooms WHERE id = c.room_id),
        reporter_name = (SELECT full_name FROM guests WHERE id = c.guest_id),
        reporter_phone = (SELECT phone FROM guests WHERE id = c.guest_id),
        resolved_at = CASE WHEN status = 'resolved' THEN updated_at END""")


def downgrade():
    op.execute("DROP TRIGGER complaint_details ON complaints")
    op.execute("DROP TRIGGER complaint_done ON complaints")
    op.execute("DROP FUNCTION complaint_details, complaint_done")
    op.execute("""ALTER TABLE complaints DROP COLUMN room_label, DROP COLUMN reporter_name,
        DROP COLUMN reporter_phone, DROP COLUMN resolved_at, DROP COLUMN resolved_by""")
    op.execute("DROP TABLE join_requests")
    op.execute("ALTER TABLE hotels DROP COLUMN join_code")
