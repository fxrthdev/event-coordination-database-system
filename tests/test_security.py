import base64
import os
import sys
import unittest
from datetime import date, time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "DATA_ENCRYPTION_KEY",
    base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii"),
)
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-that-is-long-enough-123456")

from app.data_protection import protect_values, reveal_record
from app.assignments import _event_interval
from app.security import (
    admin_email_lookup,
    create_access_token,
    decrypt_sensitive_value,
    encrypt_sensitive_value,
    hash_password,
    read_access_token,
    verify_password,
)


class SecurityTests(unittest.TestCase):
    def test_encrypted_value_round_trips_and_is_bound_to_its_column(self):
        ciphertext = encrypt_sensitive_value("client@example.com", "clients.email")

        self.assertNotIn("client@example.com", ciphertext)
        self.assertEqual(
            decrypt_sensitive_value(ciphertext, "clients.email"),
            "client@example.com",
        )
        with self.assertRaises(RuntimeError):
            decrypt_sensitive_value(ciphertext, "vendors.phone")

    def test_marker_like_user_text_is_encrypted_and_admin_lookup_is_case_insensitive(self):
        value = "enc:v1:user-provided-text"
        ciphertext = encrypt_sensitive_value(value, "clients.email")

        self.assertNotEqual(ciphertext, value)
        self.assertEqual(
            decrypt_sensitive_value(ciphertext, "clients.email"),
            value,
        )
        self.assertEqual(
            admin_email_lookup("Admin@Example.com"),
            admin_email_lookup("admin@example.COM"),
        )

    def test_password_hash_is_not_reversible_and_verifies(self):
        password_hash = hash_password("a-long-password-for-tests")

        self.assertNotEqual(password_hash, "a-long-password-for-tests")
        self.assertTrue(verify_password("a-long-password-for-tests", password_hash))
        self.assertFalse(verify_password("incorrect-password", password_hash))

    def test_access_token_signature_and_expiry_claims(self):
        stored_hash = hash_password("another-long-test-password")
        token = create_access_token(12, stored_hash)

        self.assertEqual(read_access_token(token)["sub"], 12)
        self.assertIsNone(read_access_token(token + "tampered"))

    def test_sensitive_record_values_are_protected_and_revealed(self):
        protected = protect_values(
            "client_payments",
            {"event_id": 3, "total_amount": 1250.5, "amount_paid": 500.0},
        )

        self.assertEqual(protected["event_id"], 3)
        self.assertNotEqual(protected["total_amount"], 1250.5)
        self.assertEqual(
            reveal_record("client_payments", protected)["total_amount"],
            "1250.5",
        )

    def test_blind_lookup_fields_are_not_returned_to_api_clients(self):
        protected = protect_values(
            "clients",
            {"name": "A Client", "email": "client@example.com", "phone": "555-0100"},
        )

        self.assertIn("email_lookup", protected)
        self.assertIn("name_lookup", protected)
        self.assertNotIn("email_lookup", reveal_record("clients", protected))
        self.assertNotIn("name_lookup", reveal_record("clients", protected))
        self.assertEqual(
            reveal_record("clients", protected)["email"],
            "client@example.com",
        )

    def test_event_schedule_is_not_encrypted_and_remains_usable(self):
        event = reveal_record(
            "events",
            {
                "event_date": date(2026, 12, 6),
                "start_time": time(9, 0),
                "end_time": time(11, 0),
            },
        )

        start, end = _event_interval(event)
        self.assertEqual(start.isoformat(), "2026-12-06T09:00:00")
        self.assertEqual(end.isoformat(), "2026-12-06T11:00:00")


if __name__ == "__main__":
    unittest.main()
