import getpass
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pymysql

from app.database import database_connection
from app.data_protection import protect_values
from app.security import hash_password


def create_first_admin() -> None:
    name = input("Admin name: ").strip()
    email = input("Admin email: ").strip().casefold()
    password = getpass.getpass("Password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")

    if not name or "@" not in email:
        raise SystemExit("A name and valid email address are required.")
    if len(password) < 12:
        raise SystemExit("Password must be at least 12 characters long.")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    if len(name) > 100 or len(email) > 254:
        raise SystemExit("Name or email exceeds the supported length.")

    protected_admin = protect_values("admins", {"name": name, "email": email})

    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS admin_count FROM admins;")
            if cursor.fetchone()["admin_count"]:
                raise SystemExit(
                    "An admin account already exists. Add additional admins from the app."
                )
            cursor.execute(
                """
                INSERT INTO admins (name, email, email_lookup, password_hash, is_active)
                VALUES (%s, %s, %s, %s, 1);
                """,
                (
                    protected_admin["name"],
                    protected_admin["email"],
                    protected_admin["email_lookup"],
                    hash_password(password),
                ),
            )
        conn.commit()
    except pymysql.IntegrityError as exc:
        conn.rollback()
        raise SystemExit("That admin email already exists.") from exc
    finally:
        conn.close()

    print("Initial administrator created.")


if __name__ == "__main__":
    create_first_admin()
