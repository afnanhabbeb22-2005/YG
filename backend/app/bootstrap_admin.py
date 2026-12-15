"""Create the first administrator interactively: python -m app.bootstrap_admin EMAIL"""
import getpass
import sys
from sqlalchemy import func, select, text
from app.database.connection import SessionLocal
from app.database.models import User
from app.services.auth import hash_password

def main():
    if len(sys.argv) != 2 or "@" not in sys.argv[1]:
        raise SystemExit("Usage: python -m app.bootstrap_admin ADMIN_EMAIL")
    email = sys.argv[1].strip().lower()
    password = getpass.getpass("Administrator password (12+ characters): ")
    confirm = getpass.getpass("Repeat password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match")
    db = SessionLocal()
    try:
        # Serialize first-account creation across concurrent CLI invocations.
        db.execute(text("SELECT pg_advisory_xact_lock(735271904155)"))
        if db.scalar(select(func.count()).select_from(User)):
            raise SystemExit("Bootstrap refused: a user already exists")
        user = User(email=email, password_hash=hash_password(password), global_role="administrator", is_active=True)
        db.add(user); db.commit()
        print(f"Created active administrator account for {email}")
    finally:
        db.close()

if __name__ == "__main__":
    main()
