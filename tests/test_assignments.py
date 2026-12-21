import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.assignments import EventAssignments, sync_completed_event_payments


class AssignmentCursor:
    def __init__(self):
        self.query = ""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute(self, query, _params=None):
        self.query = query

    def fetchone(self):
        return {"event_id": 17}

    def fetchall(self):
        if "FROM event_staff" in self.query:
            return (
                {"staff_id": 2, "name": "zoe", "shift_role": "Coordinator"},
                {"staff_id": 1, "name": "alex", "shift_role": "Technician"},
            )
        return ()


class AssignmentConnection:
    def cursor(self):
        return AssignmentCursor()

    def close(self):
        pass


class AssignmentTests(unittest.TestCase):
    def test_get_sorts_staff_rows_returned_as_tuple(self):
        with patch(
            "app.assignments.decrypt_sensitive_value",
            side_effect=lambda value, _field: value,
        ):
            result = EventAssignments.get(
                event_id=17,
                database_connection=AssignmentConnection,
            )

        self.assertEqual(
            [row["name"] for row in result["staff"]],
            ["alex", "zoe"],
        )

    def test_completed_event_creates_pending_payment_from_venue_rate(self):
        class Cursor:
            def __init__(self):
                self.query = ""
                self.executed = []

            def execute(self, query, params=None):
                self.query = query
                self.executed.append((query, params))

            def fetchall(self):
                if "FROM events e" in self.query:
                    return [{"event_id": 17, "base_rate": "69"}]
                return []

            def fetchone(self):
                if "FROM client_payments" in self.query:
                    return None
                return None

        cursor = Cursor()
        with patch(
            "app.assignments.decrypt_sensitive_value",
            side_effect=lambda value, _field: value,
        ), patch(
            "app.assignments.protect_values",
            side_effect=lambda _table, values: values,
        ):
            created = sync_completed_event_payments(cursor, 17)

        self.assertEqual(created, 1)
        insert_calls = [
            params
            for query, params in cursor.executed
            if "INSERT INTO client_payments" in query
        ]
        self.assertEqual(insert_calls[0][0], 17)
        self.assertEqual(insert_calls[0][1], 69.0)


if __name__ == "__main__":
    unittest.main()
