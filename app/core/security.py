"""Password, opaque-session token, CSRF token, and secure-cookie helpers for authentication."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Response

from app.core.config import Settings


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamps for all security expiry calculations."""
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    """Store only a bcrypt password hash; raw passwords must never reach the database."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Check a supplied password against its bcrypt hash safely."""
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def generate_secret() -> str:
    """Generate a high-entropy value suitable for a cookie token or CSRF token."""
    return secrets.token_urlsafe(48)


def hash_secret(secret: str) -> str:
    """Hash bearer secrets before persistence so a database leak cannot replay them directly."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def secrets_match(provided: str, expected_hash: str) -> bool:
    """Compare a supplied secret to the stored hash using constant-time comparison."""
    return hmac.compare_digest(hash_secret(provided), expected_hash)


def session_expiry(settings: Settings) -> datetime:
    """Calculate the expiry once so cookie and database records use the same lifetime."""
    return utc_now() + timedelta(hours=settings.session_ttl_hours)


def set_auth_cookies(response: Response, session_token: str, csrf_token: str, settings: Settings) -> None:
    """Set the HttpOnly session cookie and readable CSRF cookie after a successful login."""
    common = {
        "max_age": settings.session_ttl_hours * 60 * 60,
        "secure": settings.session_cookie_secure,
        "samesite": settings.session_cookie_samesite,
        "domain": settings.session_cookie_domain,
        "path": "/",
    }
    response.set_cookie(key=settings.session_cookie_name, value=session_token, httponly=True, **common)
    response.set_cookie(key=settings.csrf_cookie_name, value=csrf_token, httponly=False, **common)


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    """Expire both browser cookies after logout without exposing or reusing their values."""
    kwargs = {"domain": settings.session_cookie_domain, "path": "/"}
    response.delete_cookie(key=settings.session_cookie_name, **kwargs)
    response.delete_cookie(key=settings.csrf_cookie_name, **kwargs)


WS_TOKEN_TTL_SECONDS = 60


def _ws_signing_key(settings: Settings) -> bytes:
    """Derive a server-only HMAC key for short-lived cross-origin WebSocket tickets."""
    secret = settings.encryption_key or settings.mysql_password
    return hashlib.sha256(f"nestora-ws-token:{secret}".encode("utf-8")).digest()


def create_ws_token(account_id: str, settings: Settings, ttl_seconds: int = WS_TOKEN_TTL_SECONDS) -> str:
    """Issue a short-lived signed token so cross-origin WebSockets can authenticate without third-party cookies."""
    expires_at = int(utc_now().timestamp()) + ttl_seconds
    payload = f"{account_id}.{expires_at}"
    signature = hmac.new(_ws_signing_key(settings), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_ws_token(token: str, settings: Settings) -> str:
    """Validate a signed WebSocket ticket and return the authenticated account ID."""
    parts = token.rsplit(".", 2)
    if len(parts) != 3:
        raise ValueError("Malformed WebSocket token")
    account_id, expires_at_str, signature = parts
    payload = f"{account_id}.{expires_at_str}"
    expected = hmac.new(_ws_signing_key(settings), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError("Invalid WebSocket token signature")
    if int(expires_at_str) < int(utc_now().timestamp()):
        raise ValueError("Expired WebSocket token")
    return account_id
