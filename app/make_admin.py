import sys
from sqlalchemy import update
from app.database import SessionLocal
from app.models.access import User

with SessionLocal() as db:
    changed = db.execute(update(User).where(User.email == sys.argv[1].lower()).values(is_super_admin=True)).rowcount
    db.commit()
print("Done" if changed else "No account with that email. Register it first.")
