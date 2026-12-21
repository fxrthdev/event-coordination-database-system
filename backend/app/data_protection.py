from typing import Any

from .security import (
    decrypt_sensitive_value,
    encrypt_sensitive_value,
    sensitive_lookup,
)

LOOKUP_COLUMNS: dict[str, dict[str, str]] = {
    "admins": {"email": "email_lookup"},
    "clients": {"name": "name_lookup", "email": "email_lookup"},
}

SENSITIVE_COLUMNS: dict[str, set[str]] = {
    "admins": {"name", "email"},
    "venues": {"location"},
    "clients": {"name", "email", "phone"},
    "staff": {"name", "phone"},
    "vendors": {"contact_person", "phone"},
    "client_payments": {
        "total_amount",
        "amount_paid",
        "payment_date",
    },
    "expenses": {
        "amount",
        "payment_date",
        "description",
    },
}


def protect_values(table: str, values: dict[str, Any]) -> dict[str, Any]:
    protected = dict(values)
    for column in SENSITIVE_COLUMNS.get(table, set()).intersection(protected):
        protected[column] = encrypt_sensitive_value(
            protected[column],
            f"{table}.{column}",
        )
    for column, lookup_column in LOOKUP_COLUMNS.get(table, {}).items():
        if column in values:
            protected[lookup_column] = (
                sensitive_lookup(table, column, values[column])
                if values[column] is not None
                else None
            )
    return protected


def reveal_record(table: str, row: dict[str, Any]) -> dict[str, Any]:
    revealed = dict(row)
    for column in SENSITIVE_COLUMNS.get(table, set()).intersection(revealed):
        revealed[column] = decrypt_sensitive_value(
            revealed[column],
            f"{table}.{column}",
        )
    for lookup_column in LOOKUP_COLUMNS.get(table, {}).values():
        revealed.pop(lookup_column, None)
    return revealed
