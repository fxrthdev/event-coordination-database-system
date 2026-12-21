import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

ENCRYPTED_PREFIX = "enc:v1:"
PASSWORD_HASH_N = 2**15
PASSWORD_HASH_R = 8
PASSWORD_HASH_P = 1
PASSWORD_HASH_MAX_MEMORY = 64 * 1024 * 1024
ACCESS_TOKEN_SECONDS = 8 * 60 * 60


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def encryption_key() -> bytes:
    configured = os.getenv("DATA_ENCRYPTION_KEY", "")
    try:
        key = _b64decode(configured)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "DATA_ENCRYPTION_KEY must be a URL-safe base64-encoded 32-byte key"
        ) from exc
    if len(key) != 32:
        raise RuntimeError(
            "DATA_ENCRYPTION_KEY must be a URL-safe base64-encoded 32-byte key"
        )
    return key


def jwt_secret() -> bytes:
    secret = os.getenv("JWT_SECRET_KEY", "").encode("utf-8")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET_KEY must contain at least 32 characters")
    return secret


def sensitive_lookup(table: str, column: str, value: str) -> str:
    normalized = value.strip().casefold().encode("utf-8")
    context = f"{table}.{column}".encode("utf-8")
    return hmac.new(
        encryption_key(),
        b"lookup:" + context + b":" + normalized,
        hashlib.sha256,
    ).hexdigest()


def admin_email_lookup(email: str) -> str:
    return sensitive_lookup("admins", "email", email)


def validate_security_settings() -> None:
    encryption_key()
    jwt_secret()


def encrypt_sensitive_value(value: Any, context: str) -> Any:
    if value is None:
        return None

    plaintext = str(value).encode("utf-8")
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(encryption_key()).encrypt(
        nonce,
        plaintext,
        context.encode("utf-8"),
    )
    return ENCRYPTED_PREFIX + _b64encode(nonce + ciphertext)


def decrypt_sensitive_value(value: Any, context: str) -> Any:
    if not isinstance(value, str) or not value.startswith(ENCRYPTED_PREFIX):
        return value
    try:
        payload = _b64decode(value[len(ENCRYPTED_PREFIX):])
        plaintext = AESGCM(encryption_key()).decrypt(
            payload[:12],
            payload[12:],
            context.encode("utf-8"),
        )
        return plaintext.decode("utf-8")
    except (ValueError, InvalidTag, UnicodeDecodeError) as exc:
        raise RuntimeError(
            f"Could not decrypt {context}; check the encryption key and database value"
        ) from exc


def hash_password(password: str) -> str:
    if not password or len(password) > 1024:
        raise ValueError("Password length must be between 1 and 1024 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=PASSWORD_HASH_N,
        r=PASSWORD_HASH_R,
        p=PASSWORD_HASH_P,
        maxmem=PASSWORD_HASH_MAX_MEMORY,
        dklen=64,
    )
    return "scrypt${}${}${}${}${}".format(
        PASSWORD_HASH_N,
        PASSWORD_HASH_R,
        PASSWORD_HASH_P,
        _b64encode(salt),
        _b64encode(digest),
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, n, r, p, salt, expected = stored_hash.split("$", 5)
        if (
            algorithm != "scrypt"
            or int(n) != PASSWORD_HASH_N
            or int(r) != PASSWORD_HASH_R
            or int(p) != PASSWORD_HASH_P
            or len(_b64decode(salt)) != 16
            or len(_b64decode(expected)) != 64
        ):
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=PASSWORD_HASH_MAX_MEMORY,
            dklen=64,
        )
        return hmac.compare_digest(actual, _b64decode(expected))
    except (ValueError, TypeError):
        return False


def create_access_token(admin_id: int, stored_password_hash: str) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": admin_id,
        "pwd": hashlib.sha256(stored_password_hash.encode("utf-8")).hexdigest(),
        "iat": now,
        "exp": now + ACCESS_TOKEN_SECONDS,
        "jti": secrets.token_urlsafe(12),
    }
    signing_input = "{}.{}".format(
        _b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
        _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
    )
    signature = hmac.new(
        jwt_secret(), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    return "{}.{}".format(signing_input, _b64encode(signature))


def read_access_token(token: str) -> dict[str, Any] | None:
    try:
        header_part, payload_part, signature_part = token.split(".")
        signing_input = "{}.{}".format(header_part, payload_part)
        expected = hmac.new(
            jwt_secret(), signing_input.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _b64decode(signature_part)):
            return None
        header = json.loads(_b64decode(header_part))
        payload = json.loads(_b64decode(payload_part))
        if header != {"alg": "HS256", "typ": "JWT"}:
            return None
        if not isinstance(payload.get("sub"), int) or payload.get("exp", 0) <= time.time():
            return None
        if not isinstance(payload.get("pwd"), str):
            return None
        return payload
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
