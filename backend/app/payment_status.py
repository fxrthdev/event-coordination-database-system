from typing import Literal

PaymentStatus = Literal["Pending", "Partially Paid", "Paid", "Overdue"]

PAYMENT_STATUSES = (
    "Pending",
    "Partially Paid",
    "Paid",
    "Overdue",
)


def normalize_payment_status(value: str) -> str:
    if value == "Completed":
        return "Paid"
    if value not in PAYMENT_STATUSES:
        raise ValueError(f"Unknown payment status: {value}")
    return value
