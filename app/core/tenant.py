from contextlib import contextmanager
from sqlalchemy import text


@contextmanager
def tenant(db, hotel_id):
    """Inside this block the database itself only shows this hotel's rows.
    If an error occurs, the rollback restores the normal role."""
    db.execute(text("SELECT set_config('app.hotel_id', :h, true)"), {"h": str(hotel_id)})
    db.execute(text("SET LOCAL ROLE hotelos_app"))
    yield db
    db.flush()
    db.execute(text("RESET ROLE"))
