import os
from pathlib import Path

import pymysql
from dotenv import load_dotenv

from .data_protection import LOOKUP_COLUMNS, SENSITIVE_COLUMNS

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "event_coordination_db"),
    "cursorclass": pymysql.cursors.DictCursor,
}


def database_connection():
    if "DB_PASSWORD" not in os.environ:
        raise RuntimeError(
            "Set DB_PASSWORD in the project .env file before connecting to MySQL"
        )
    return pymysql.connect(**DB_CONFIG)


def initialize_database():
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                    admin_id INT UNSIGNED NULL,
                    action VARCHAR(10) NOT NULL,
                    resource VARCHAR(100) NOT NULL,
                    record_id VARCHAR(64) NULL,
                    ip_address CHAR(64) NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (log_id),
                    KEY idx_audit_logs_admin_created (admin_id, created_at),
                    CONSTRAINT fk_audit_logs_admin
                        FOREIGN KEY (admin_id) REFERENCES admins (admin_id)
                        ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """
            )
            for table, columns in SENSITIVE_COLUMNS.items():
                cursor.execute(f"SHOW COLUMNS FROM `{table}`;")
                column_types = {
                    row["Field"]: row["Type"].lower()
                    for row in cursor.fetchall()
                }
                unprepared = [
                    column
                    for column in columns
                    if not column_types.get(column, "").startswith("longtext")
                ]
                if unprepared:
                    raise RuntimeError(
                        "Encrypted database columns are not ready. Run "
                        "backend/migrate_sensitive_data.py first; "
                        f"{table}: {', '.join(sorted(unprepared))}"
                    )

            cursor.execute("SHOW COLUMNS FROM client_payments LIKE 'payment_status';")
            payment_status_column = cursor.fetchone()
            payment_status_type = (
                payment_status_column["Type"].lower()
                if payment_status_column
                else ""
            )
            if (
                payment_status_type
                != "enum('pending','partially paid','paid','overdue')"
            ):
                raise RuntimeError(
                    "Payment status ENUM does not match the supported values. Run "
                    "backend/migrate_payment_status.py first."
                )

            cursor.execute("SHOW TABLES LIKE 'security_migrations';")
            if cursor.fetchone() is None:
                raise RuntimeError(
                    "Sensitive data migration is not complete. Run "
                    "backend/migrate_sensitive_data.py before starting the API."
                )
            cursor.execute(
                """
                SELECT migration_name
                FROM security_migrations
                WHERE migration_name = 'sensitive_data_encryption_v1';
                """
            )
            if cursor.fetchone() is None:
                raise RuntimeError(
                    "Sensitive data migration is not complete. Run "
                    "backend/migrate_sensitive_data.py before starting the API."
                )

            for table, columns in LOOKUP_COLUMNS.items():
                for source_column, lookup_column in columns.items():
                    cursor.execute(
                        f"SHOW COLUMNS FROM `{table}` LIKE '{lookup_column}';"
                    )
                    if cursor.fetchone() is None:
                        raise RuntimeError(
                            "Encrypted field lookup is missing. Run "
                            "backend/migrate_sensitive_data.py first; "
                            f"{table}.{source_column}"
                        )
                    if table == "admins":
                        cursor.execute(f"SHOW INDEX FROM `{table}`;")
                        lookup_is_unique = any(
                            row["Column_name"] == lookup_column
                            and row["Non_unique"] == 0
                            for row in cursor.fetchall()
                        )
                        if not lookup_is_unique:
                            raise RuntimeError(
                                "Admin email lookup index is missing. Run "
                                "backend/migrate_sensitive_data.py first."
                            )
        conn.commit()
    finally:
        conn.close()