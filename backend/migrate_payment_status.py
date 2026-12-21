import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import database_connection
from app.payment_status import normalize_payment_status
from app.security import decrypt_sensitive_value, ENCRYPTED_PREFIX

MIGRATION_SQL = BACKEND_DIR / "migrations" / "20261208_payment_status_enum.sql"


def migrate_payment_status() -> None:
    print("Back up the database before continuing.")
    if input('Type "MIGRATE" to convert payment statuses and apply the ENUM: ').strip() != "MIGRATE":
        print("Migration cancelled.")
        return

    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT payment_id, payment_status FROM client_payments;")
            rows = cursor.fetchall()
            normalized_rows = []
            for row in rows:
                stored_value = row["payment_status"]
                plain_value = decrypt_sensitive_value(
                    stored_value,
                    "client_payments.payment_status",
                )
                normalized_rows.append(
                    (
                        normalize_payment_status(str(plain_value)),
                        row["payment_id"],
                        stored_value,
                    )
                )

            for status, payment_id, stored_value in normalized_rows:
                if (
                    status != stored_value
                    or (
                        isinstance(stored_value, str)
                        and stored_value.startswith(ENCRYPTED_PREFIX)
                    )
                ):
                    cursor.execute(
                        """
                        UPDATE client_payments
                        SET payment_status = %s
                        WHERE payment_id = %s;
                        """,
                        (status, payment_id),
                    )
        conn.commit()

        with conn.cursor() as cursor:
            cursor.execute(MIGRATION_SQL.read_text(encoding="utf-8"))
        conn.commit()
        print(f"Payment status ENUM applied to {len(rows)} payment record(s).")
    finally:
        conn.close()


if __name__ == "__main__":
    migrate_payment_status()
