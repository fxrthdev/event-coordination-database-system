import os
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "DATA_ENCRYPTION_KEY",
    "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
)
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-that-is-long-enough-123456")

from pydantic import ValidationError

from app.models import ExpenseInput, PaymentInput, PaymentPatch
from app.payment_status import PAYMENT_STATUSES, normalize_payment_status


class PaymentStatusTests(unittest.TestCase):
    def test_expense_can_be_unlinked_from_event_and_vendor(self):
        expense = ExpenseInput(expense_category="Office supplies", amount=25)

        self.assertIsNone(expense.event_id)
        self.assertIsNone(expense.vendor_id)

    def test_payment_models_accept_only_supported_statuses(self):
        for status in PAYMENT_STATUSES:
            self.assertEqual(
                PaymentPatch(payment_status=status).payment_status,
                status,
            )

        with self.assertRaises(ValidationError):
            PaymentInput(
                event_id=1,
                total_amount=100,
                payment_status="Completed",
            )

    def test_legacy_completed_status_migrates_to_paid(self):
        self.assertEqual(normalize_payment_status("Completed"), "Paid")
        with self.assertRaises(ValueError):
            normalize_payment_status("Unknown")


if __name__ == "__main__":
    unittest.main()
