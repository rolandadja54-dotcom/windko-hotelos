"""Block overlapping bookings for the same room"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute("""
        ALTER TABLE reservations ADD CONSTRAINT ex_reservations_no_overlap
        EXCLUDE USING gist (room_id WITH =, daterange(check_in, check_out) WITH &&)
        WHERE (status IN ('pending','confirmed','checked_in'))
    """)


def downgrade():
    op.execute("ALTER TABLE reservations DROP CONSTRAINT ex_reservations_no_overlap")
