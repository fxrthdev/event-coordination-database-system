import base64
import importlib
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "DATA_ENCRYPTION_KEY",
    base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii"),
)
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-that-is-long-enough-123456")

from fastapi.testclient import TestClient

import main
from app import auth
from app.data_protection import protect_values
from app.security import admin_email_lookup, hash_password


class FakeCursor:
    def __init__(self, admin_record):
        self.admin_record = admin_record
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute(self, query, params=None):
        if "WHERE email_lookup = %s" in query:
            self.result = (
                dict(self.admin_record)
                if params and params[0] == self.admin_record["email_lookup"]
                else None
            )
        elif "WHERE admin_id = %s AND is_active = 1" in query:
            self.result = (
                dict(self.admin_record)
                if params and params[0] == self.admin_record["admin_id"]
                else None
            )

    def fetchone(self):
        return self.result


class FakeConnection:
    def __init__(self, admin_record):
        self.admin_record = admin_record

    def cursor(self):
        return FakeCursor(self.admin_record)

    def commit(self):
        pass

    def close(self):
        pass


class ApiSecurityTests(unittest.TestCase):
    def test_api_docs_are_enabled_only_by_explicit_setting(self):
        previous_setting = os.environ.get("ENABLE_API_DOCS")
        try:
            with patch.dict(os.environ, {"ENABLE_API_DOCS": "true"}):
                docs_main = importlib.reload(main)
                with patch.object(docs_main, "initialize_database"), patch.object(
                    docs_main, "validate_security_settings"
                ):
                    with TestClient(docs_main.app) as client:
                        docs = client.get("/docs")
                        schema = client.get("/openapi.json")
                        protected = client.get("/events")

            self.assertEqual(docs.status_code, 200)
            self.assertEqual(schema.status_code, 200)
            self.assertEqual(protected.status_code, 401)
            openapi = schema.json()
            self.assertEqual(
                openapi["components"]["securitySchemes"]["BearerAuth"],
                {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                },
            )
            self.assertEqual(openapi["paths"]["/events"]["get"]["security"], [{"BearerAuth": []}])
            self.assertEqual(openapi["paths"]["/auth/login"]["post"]["security"], [])
        finally:
            if previous_setting is None:
                os.environ.pop("ENABLE_API_DOCS", None)
            else:
                os.environ["ENABLE_API_DOCS"] = previous_setting
            importlib.reload(main)

    def test_api_routes_require_admin_authentication(self):
        with patch("main.initialize_database"), patch("main.validate_security_settings"):
            with TestClient(main.app) as client:
                response = client.get("/events")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Admin authentication required")

    def test_cors_preflight_does_not_require_admin_token(self):
        with patch("main.initialize_database"), patch("main.validate_security_settings"):
            with TestClient(main.app) as client:
                response = client.options(
                    "/events",
                    headers={
                        "Origin": "http://localhost:8080",
                        "Access-Control-Request-Method": "GET",
                    },
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "http://localhost:8080",
        )

    def test_login_returns_token_and_unlocks_protected_routes(self):
        email = "admin@example.com"
        stored_password = "a-secure-password-for-tests"
        admin_record = {
            "admin_id": 7,
            **protect_values("admins", {"name": "Test Admin", "email": email}),
            "email_lookup": admin_email_lookup(email),
            "password_hash": hash_password(stored_password),
            "is_active": 1,
        }
        connection_factory = lambda: FakeConnection(admin_record)

        with patch("main.initialize_database"), patch(
            "main.validate_security_settings"
        ), patch.object(auth, "database_connection", connection_factory):
            with TestClient(main.app) as client:
                login_response = client.post(
                    "/auth/login",
                    json={"email": email, "password": stored_password},
                )
                token = login_response.json()["access_token"]
                current_admin = client.get(
                    "/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                )

        self.assertEqual(login_response.status_code, 200)
        self.assertNotIn("password_hash", login_response.json()["admin"])
        self.assertEqual(current_admin.status_code, 200)
        self.assertEqual(current_admin.json()["email"], email)


if __name__ == "__main__":
    unittest.main()
