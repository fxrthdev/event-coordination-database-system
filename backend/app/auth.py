import hashlib
import hmac
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from typing import Any

import pymysql
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .database import database_connection
from .data_protection import protect_values, reveal_record
from .security import (
    admin_email_lookup,
    create_access_token,
    decrypt_sensitive_value,
    hash_password,
    jwt_secret,
    verify_password,
)

router = APIRouter()

_failed_logins: dict[str, deque[float]] = defaultdict(deque)
_login_lock = threading.Lock()
_login_window_seconds = 15 * 60
_login_attempt_limit = 10
_dummy_password_hash = hash_password("invalid-login-timing-placeholder")


def _ip_fingerprint(ip_address: str | None) -> str | None:
    if ip_address is None:
        return None
    return hmac.new(
        jwt_secret(),
        ip_address.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


class LoginInput(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class AdminCreateInput(BaseModel):
    name: str = Field(max_length=100)
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=1024)


class AdminStatusInput(BaseModel):
    is_active: bool


class AdminPasswordInput(BaseModel):
    password: str = Field(min_length=12, max_length=1024)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _check_login_limit(ip_address: str) -> None:
    now = time.monotonic()
    with _login_lock:
        attempts = _failed_logins[ip_address]
        while attempts and now - attempts[0] > _login_window_seconds:
            attempts.popleft()
        if len(attempts) >= _login_attempt_limit:
            raise HTTPException(
                status_code=429,
                detail="Too many failed sign-in attempts. Try again later.",
                headers={"Retry-After": str(_login_window_seconds)},
            )


def _record_failed_login(ip_address: str) -> None:
    with _login_lock:
        _failed_logins[ip_address].append(time.monotonic())


def _clear_failed_logins(ip_address: str) -> None:
    with _login_lock:
        _failed_logins.pop(ip_address, None)


def find_active_admin(admin_id: int) -> dict[str, Any] | None:
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT admin_id, name, email, password_hash, is_active
                FROM admins
                WHERE admin_id = %s AND is_active = 1;
                """,
                (admin_id,),
            )
            admin = cursor.fetchone()
            return reveal_record("admins", admin) if admin else None
    finally:
        conn.close()


def record_audit_log(
    *,
    admin_id: int | None,
    action: str,
    resource: str,
    record_id: str | None,
    ip_address: str | None,
) -> None:
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO audit_logs (admin_id, action, resource, record_id, ip_address)
                VALUES (%s, %s, %s, %s, %s);
                """,
                (
                    admin_id,
                    action,
                    resource,
                    record_id,
                    _ip_fingerprint(ip_address),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def authenticate_token(token: str) -> dict[str, Any] | None:
    from .security import read_access_token

    claims = read_access_token(token)
    if claims is None:
        return None
    admin = find_active_admin(claims["sub"])
    if admin is None:
        return None
    current_password_version = hashlib.sha256(
        admin["password_hash"].encode("utf-8")
    ).hexdigest()
    if not hmac.compare_digest(current_password_version, claims["pwd"]):
        return None
    return admin


@router.post("/auth/login")
def login(credentials: LoginInput, request: Request):
    ip_address = _client_ip(request)
    _check_login_limit(ip_address)
    email = credentials.email.strip().casefold()

    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT admin_id, name, email, email_lookup, password_hash, is_active
                FROM admins
                WHERE email_lookup = %s
                LIMIT 1;
                """,
                (admin_email_lookup(email),),
            )
            admin = cursor.fetchone()
            stored_hash = (
                admin["password_hash"] if admin else _dummy_password_hash
            )
            password_matches = verify_password(credentials.password, stored_hash)
            if not admin or not admin["is_active"] or not password_matches:
                _record_failed_login(ip_address)
                raise HTTPException(
                    status_code=401,
                    detail="Invalid email or password",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            cursor.execute(
                "UPDATE admins SET last_login = %s WHERE admin_id = %s;",
                (datetime.now(), admin["admin_id"]),
            )
        conn.commit()
    finally:
        conn.close()

    admin = reveal_record("admins", admin)
    _clear_failed_logins(ip_address)
    record_audit_log(
        admin_id=admin["admin_id"],
        action="LOGIN",
        resource="auth",
        record_id=str(admin["admin_id"]),
        ip_address=ip_address,
    )
    return {
        "access_token": create_access_token(
            admin["admin_id"], admin["password_hash"]
        ),
        "token_type": "bearer",
        "expires_in": 8 * 60 * 60,
        "admin": {
            "admin_id": admin["admin_id"],
            "name": admin["name"],
            "email": admin["email"],
        },
    }


@router.get("/auth/me")
def get_current_admin(request: Request):
    admin = request.state.admin
    return {
        "admin_id": admin["admin_id"],
        "name": admin["name"],
        "email": admin["email"],
    }


@router.get("/admins")
def list_admins():
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT admin_id, name, email, is_active, created_at, last_login
                FROM admins
                ORDER BY admin_id;
                """
            )
            return {
                "admins": [
                    reveal_record("admins", row) for row in cursor.fetchall()
                ]
            }
    finally:
        conn.close()


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT logs.log_id, logs.admin_id, admins.name AS admin_name,
                       admins.email AS admin_email, logs.action, logs.resource,
                       logs.record_id, logs.ip_address, logs.created_at
                FROM audit_logs AS logs
                LEFT JOIN admins ON admins.admin_id = logs.admin_id
                ORDER BY logs.created_at DESC, logs.log_id DESC
                LIMIT %s OFFSET %s;
                """,
                (limit, offset),
            )
            rows = cursor.fetchall()
            for row in rows:
                row["admin_name"] = decrypt_sensitive_value(
                    row["admin_name"], "admins.name"
                )
                row["admin_email"] = decrypt_sensitive_value(
                    row["admin_email"], "admins.email"
                )
            return {"audit_logs": rows}
    finally:
        conn.close()


@router.post("/admins", status_code=201)
def create_admin(admin_input: AdminCreateInput):
    name = admin_input.name.strip()
    email = admin_input.email.strip().casefold()
    if not name or "@" not in email:
        raise HTTPException(status_code=422, detail="A name and valid email are required")
    if len(admin_input.password) < 12:
        raise HTTPException(
            status_code=422,
            detail="Passwords must be at least 12 characters long",
        )
    protected_admin = protect_values(
        "admins", {"name": name, "email": email}
    )

    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO admins (name, email, email_lookup, password_hash, is_active)
                VALUES (%s, %s, %s, %s, 1);
                """,
                (
                    protected_admin["name"],
                    protected_admin["email"],
                    protected_admin["email_lookup"],
                    hash_password(admin_input.password),
                ),
            )
            admin_id = cursor.lastrowid
        conn.commit()
    except pymysql.IntegrityError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=409, detail="An admin account with that email already exists"
        ) from exc
    finally:
        conn.close()
    return {"admin_id": admin_id, "name": name, "email": email, "is_active": True}


@router.patch("/admins/{admin_id}")
def set_admin_status(admin_id: int, update: AdminStatusInput):
    conn = database_connection()
    try:
        conn.begin()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT admin_id, is_active FROM admins ORDER BY admin_id FOR UPDATE;"
            )
            admins = cursor.fetchall()
            admin = next(
                (record for record in admins if record["admin_id"] == admin_id),
                None,
            )
            if admin is None:
                raise HTTPException(status_code=404, detail="Admin not found")
            active_count = sum(bool(record["is_active"]) for record in admins)
            if admin["is_active"] and not update.is_active and active_count <= 1:
                raise HTTPException(
                    status_code=409,
                    detail="At least one active admin account must remain",
                )
            cursor.execute(
                "UPDATE admins SET is_active = %s WHERE admin_id = %s;",
                (update.is_active, admin_id),
            )
        conn.commit()
    finally:
        conn.close()
    return {"admin_id": admin_id, "is_active": update.is_active}


@router.put("/admins/{admin_id}/password")
def reset_admin_password(admin_id: int, update: AdminPasswordInput):
    if len(update.password) < 12:
        raise HTTPException(
            status_code=422,
            detail="Passwords must be at least 12 characters long",
        )
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE admins SET password_hash = %s WHERE admin_id = %s;",
                (hash_password(update.password), admin_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Admin not found")
        conn.commit()
    finally:
        conn.close()
    return {"admin_id": admin_id, "password_updated": True}
