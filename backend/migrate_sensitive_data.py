import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data_protection import LOOKUP_COLUMNS, SENSITIVE_COLUMNS
from app.database import database_connection
from app.security import (
    ENCRYPTED_PREFIX,
    decrypt_sensitive_value,
    encrypt_sensitive_value,
    sensitive_lookup,
    validate_security_settings,
)

PRIMARY_KEYS = {
    "admins": "admin_id",
    "venues": "venue_id",
    "clients": "client_id",
    "events": "event_id",
    "services": "service_id",
    "staff": "staff_id",
    "vendors": "vendor_id",
    "client_payments": "payment_id",
    "expenses": "expense_id",
}

NULLABLE_COLUMNS = {
    ("events", "description"),
    ("client_payments", "payment_date"),
    ("expenses", "payment_date"),
    ("expenses", "description"),
}

LEGACY_SENSITIVE_COLUMNS = {
    "admins": {"name", "email"},
    "venues": {"name", "location", "base_rate"},
    "clients": {"name", "email", "phone"},
    "events": {"title", "description", "event_date", "start_time", "end_time"},
    "services": {"unit_price"},
    "staff": {"name", "phone"},
    "vendors": {"contact_person", "phone"},
    "client_payments": {"total_amount", "amount_paid", "payment_date"},
    "expenses": {"expense_category", "amount", "payment_date", "description"},
}

RESTORE_COLUMN_TYPES = {
    ("venues", "name"): "VARCHAR(100)",
    ("venues", "base_rate"): "DECIMAL(10,2)",
    ("events", "title"): "VARCHAR(255)",
    ("events", "description"): "TEXT NULL",
    ("events", "event_date"): "DATE",
    ("events", "start_time"): "TIME",
    ("events", "end_time"): "TIME",
    ("services", "unit_price"): "DECIMAL(10,2)",
    ("expenses", "expense_category"): "VARCHAR(100)",
    ("expenses", "amount"): "DECIMAL(12,2)",
    ("expenses", "payment_date"): "DATE NULL",
    ("expenses", "description"): "TEXT NULL",
}


def _prepare_lookup_columns(cursor) -> dict[tuple[str, str], str | None]:
    index_modes: dict[tuple[str, str], str | None] = {}
    for table, columns in LOOKUP_COLUMNS.items():
        cursor.execute(f"SHOW INDEX FROM `{table}`;")
        indexes = cursor.fetchall()
        for column, lookup_column in columns.items():
            source_indexes = [
                row for row in indexes if row["Column_name"] == column
            ]
            lookup_indexes = [
                row for row in indexes if row["Column_name"] == lookup_column
            ]
            source_keys: dict[str, list[dict]] = {}
            for row in source_indexes:
                source_keys.setdefault(row["Key_name"], []).append(row)
            if any(len(rows) != 1 for rows in source_keys.values()):
                raise RuntimeError(
                    f"Cannot migrate composite index on {table}.{column}; "
                    "preserve or remove it manually before retrying."
                )
            if "PRIMARY" in source_keys:
                raise RuntimeError(
                    f"Cannot encrypt primary key column {table}.{column}."
                )

            modes = [
                "unique" if row["Non_unique"] == 0 else "index"
                for row in source_indexes + lookup_indexes
            ]
            if table == "admins" and column == "email":
                modes.append("unique")
            index_modes[(table, lookup_column)] = (
                "unique" if "unique" in modes else "index" if modes else None
            )

            for index_name in source_keys:
                cursor.execute(
                    f"ALTER TABLE `{table}` DROP INDEX `{index_name}`;"
                )

            cursor.execute(
                f"SHOW COLUMNS FROM `{table}` LIKE '{lookup_column}';"
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    f"ALTER TABLE `{table}` "
                    f"ADD COLUMN `{lookup_column}` CHAR(64) NULL;"
                )
    return index_modes


def _validate_sensitive_indexes(cursor) -> None:
    for table, columns in SENSITIVE_COLUMNS.items():
        cursor.execute(f"SHOW INDEX FROM `{table}`;")
        indexes = cursor.fetchall()
        index_columns: dict[str, list[dict]] = {}
        for row in indexes:
            index_columns.setdefault(row["Key_name"], []).append(row)
        supported_columns = set(LOOKUP_COLUMNS.get(table, {}))
        for index_name, rows in index_columns.items():
            indexed_sensitive = [
                row["Column_name"] for row in rows if row["Column_name"] in columns
            ]
            if not indexed_sensitive:
                continue
            if (
                index_name == "PRIMARY"
                or len(rows) != 1
                or indexed_sensitive[0] not in supported_columns
            ):
                raise RuntimeError(
                    f"Sensitive index `{index_name}` on {table} cannot be "
                    "migrated automatically. Review that index before retrying."
                )


def _ensure_lookup_indexes(cursor, index_modes: dict[tuple[str, str], str | None]) -> None:
    for (table, lookup_column), mode in index_modes.items():
        if mode is None:
            continue
        cursor.execute(f"SHOW INDEX FROM `{table}`;")
        indexes = [
            row for row in cursor.fetchall()
            if row["Column_name"] == lookup_column
        ]
        has_unique = any(row["Non_unique"] == 0 for row in indexes)
        if mode == "unique" and not has_unique:
            for index_name in {row["Key_name"] for row in indexes}:
                cursor.execute(
                    f"ALTER TABLE `{table}` DROP INDEX `{index_name}`;"
                )
            cursor.execute(
                f"ALTER TABLE `{table}` "
                f"ADD UNIQUE KEY `uq_{table}_{lookup_column}` (`{lookup_column}`);"
            )
        elif mode == "index" and not indexes:
            cursor.execute(
                f"ALTER TABLE `{table}` "
                f"ADD KEY `idx_{table}_{lookup_column}` (`{lookup_column}`);"
            )


def migrate_sensitive_data() -> None:
    validate_security_settings()
    print("Back up event_coordination_db before continuing.")
    if input('Type "ENCRYPT" to migrate sensitive columns: ').strip() != "ENCRYPT":
        print("Migration cancelled.")
        return

    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS security_migrations (
                    migration_name VARCHAR(100) NOT NULL,
                    completed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (migration_name)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """
            )
            _validate_sensitive_indexes(cursor)
            index_modes = _prepare_lookup_columns(cursor)
            cursor.execute(
                "ALTER TABLE admins MODIFY COLUMN `name` LONGTEXT NOT NULL, "
                "MODIFY COLUMN `email` LONGTEXT NOT NULL;"
            )
            for table, columns in SENSITIVE_COLUMNS.items():
                for column in sorted(columns):
                    nullable = (table, column) in NULLABLE_COLUMNS
                    null_sql = "NULL" if nullable else "NOT NULL"
                    cursor.execute(
                        f"ALTER TABLE `{table}` MODIFY COLUMN `{column}` LONGTEXT {null_sql};"
                    )
        conn.commit()

        removed_columns: dict[str, set[str]] = {}
        for table, legacy_columns in LEGACY_SENSITIVE_COLUMNS.items():
            removed = legacy_columns.difference(SENSITIVE_COLUMNS.get(table, set()))
            if removed:
                removed_columns[table] = removed

        with conn.cursor() as cursor:
            for table, columns in removed_columns.items():
                primary_key = PRIMARY_KEYS[table]
                selected = sorted(columns)
                column_sql = ", ".join(
                    f"`{column}`" for column in [primary_key, *selected]
                )
                cursor.execute(f"SELECT {column_sql} FROM `{table}`;")
                rows = cursor.fetchall()
                for row in rows:
                    plaintext_values = {
                        column: decrypt_sensitive_value(
                            row[column], f"{table}.{column}"
                        )
                        for column in selected
                    }
                    assignments = ", ".join(
                        f"`{column}` = %s" for column in selected
                    )
                    cursor.execute(
                        f"UPDATE `{table}` SET {assignments} "
                        f"WHERE `{primary_key}` = %s;",
                        [*plaintext_values.values(), row[primary_key]],
                    )
            conn.commit()

        with conn.cursor() as cursor:
            for (table, column), type_sql in RESTORE_COLUMN_TYPES.items():
                if column not in removed_columns.get(table, set()):
                    continue
                cursor.execute(
                    f"ALTER TABLE `{table}` MODIFY COLUMN "
                    f"`{column}` {type_sql};"
                )

            cursor.execute("SHOW COLUMNS FROM venues LIKE 'name_lookup';")
            if cursor.fetchone() is not None:
                cursor.execute("SHOW INDEX FROM venues;")
                lookup_indexes = {
                    row["Key_name"]
                    for row in cursor.fetchall()
                    if row["Column_name"] == "name_lookup"
                }
                for index_name in lookup_indexes:
                    cursor.execute(
                        f"ALTER TABLE venues DROP INDEX `{index_name}`;"
                    )
                cursor.execute(
                    "ALTER TABLE venues DROP COLUMN name_lookup;"
                )
        conn.commit()

        migrated_rows = 0
        with conn.cursor() as cursor:
            for table, columns in SENSITIVE_COLUMNS.items():
                primary_key = PRIMARY_KEYS[table]
                selected_columns = sorted(columns)
                extra_columns = list(LOOKUP_COLUMNS.get(table, {}).values())
                column_sql = ", ".join(
                    f"`{column}`"
                    for column in [primary_key, *selected_columns, *extra_columns]
                )
                cursor.execute(f"SELECT {column_sql} FROM `{table}`;")
                rows = cursor.fetchall()
                for row in rows:
                    protected_values = {
                        column: (
                            row[column]
                            if isinstance(row[column], str)
                            and row[column].startswith(ENCRYPTED_PREFIX)
                            and decrypt_sensitive_value(
                                row[column], f"{table}.{column}"
                            )
                            is not None
                            else encrypt_sensitive_value(
                                row[column], f"{table}.{column}"
                            )
                        )
                        for column in selected_columns
                    }
                    for column, lookup_column in LOOKUP_COLUMNS.get(table, {}).items():
                        plain_value = decrypt_sensitive_value(
                            row[column], f"{table}.{column}"
                        )
                        protected_values[lookup_column] = (
                            sensitive_lookup(table, column, plain_value)
                            if plain_value is not None
                            else None
                        )
                    assignments = ", ".join(
                        f"`{column}` = %s" for column in selected_columns
                    )
                    if extra_columns:
                        assignments += ", " + ", ".join(
                            f"`{column}` = %s" for column in extra_columns
                        )
                    cursor.execute(
                        f"UPDATE `{table}` SET {assignments} WHERE `{primary_key}` = %s;",
                        [*protected_values.values(), row[primary_key]],
                    )
                    migrated_rows += 1
                conn.commit()
        with conn.cursor() as cursor:
            for table, columns in LOOKUP_COLUMNS.items():
                for lookup_column in columns.values():
                    cursor.execute(
                        f"ALTER TABLE `{table}` "
                        f"MODIFY COLUMN `{lookup_column}` CHAR(64) NOT NULL;"
                    )
            _ensure_lookup_indexes(cursor, index_modes)
        conn.commit()
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO security_migrations (migration_name)
                VALUES ('sensitive_data_encryption_v1')
                ON DUPLICATE KEY UPDATE completed_at = CURRENT_TIMESTAMP;
                """
            )
        conn.commit()
        print(f"Encrypted sensitive fields in {migrated_rows} database rows.")
    finally:
        conn.close()


if __name__ == "__main__":
    migrate_sensitive_data()
