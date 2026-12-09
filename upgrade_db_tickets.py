"""Upgrade script to add the activity_tickets table and default approval settings."""
from database import engine, Base, SessionLocal, seed_default_settings

def upgrade():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_default_settings(db)
        print("activity_tickets table and default approval settings verified.")
    finally:
        db.close()

if __name__ == "__main__":
    upgrade()
