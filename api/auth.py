"""
api/auth.py — Authentication & authorization utilities.

Supports:
1. Short-lived signed HS256 JWT tokens (Authorization: Bearer <token> or X-Admin-Key: <token>)
2. Direct static ADMIN_API_KEY for backward compatibility and administrative scripting
3. Query param (?key= or ?token=) for inline browser tabs (e.g. document preview)
"""

import base64
import hashlib
import hmac
import json
import secrets
import sys
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

import config

_API_KEY_HEADER = APIKeyHeader(name="X-Admin-Key", auto_error=False)
_AUTH_HEADER    = APIKeyHeader(name="Authorization", auto_error=False)


def create_admin_token(expires_in: int = 14400) -> str:
    """
    Generate a signed HS256 JWT valid for expires_in seconds (default 4 hours).
    Zero external dependencies: uses standard library hmac + hashlib + base64.
    """
    secret = (config.ADMIN_API_KEY or "fallback_secret").encode("utf-8")
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    payload = {
        "sub": "admin",
        "iat": now,
        "exp": now + expires_in,
    }

    h_b64 = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip("=")
    p_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    signing_input = f"{h_b64}.{p_b64}".encode("utf-8")

    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).decode().rstrip("=")

    return f"{h_b64}.{p_b64}.{s_b64}"


def verify_admin_token(token: str) -> bool:
    """
    Verify an HS256 JWT token against ADMIN_API_KEY secret and expiration time.
    Returns True if valid and unexpired; False otherwise.
    """
    try:
        parts = token.strip().split(".")
        if len(parts) != 3:
            return False

        h_b64, p_b64, s_b64 = parts
        secret = (config.ADMIN_API_KEY or "fallback_secret").encode("utf-8")
        signing_input = f"{h_b64}.{p_b64}".encode("utf-8")
        expected_sig = hmac.new(secret, signing_input, hashlib.sha256).digest()

        # Add base64 padding
        rem = len(s_b64) % 4
        padded_s = s_b64 + ("=" * (4 - rem) if rem else "")
        provided_sig = base64.urlsafe_b64decode(padded_s.encode("utf-8"))

        if not secrets.compare_digest(expected_sig, provided_sig):
            return False

        rem_p = len(p_b64) % 4
        padded_p = p_b64 + ("=" * (4 - rem_p) if rem_p else "")
        payload = json.loads(base64.urlsafe_b64decode(padded_p.encode("utf-8")).decode("utf-8"))

        if payload.get("exp", 0) < int(time.time()):
            return False

        return payload.get("sub") == "admin"
    except Exception:
        return False


def require_admin_key(
    request: Request,
    key_header: Optional[str] = Security(_API_KEY_HEADER),
    auth_header: Optional[str] = Security(_AUTH_HEADER),
) -> None:
    """
    FastAPI dependency: enforces admin authentication.
    Accepts:
      1. Authorization: Bearer <jwt_token>
      2. X-Admin-Key: <jwt_token | admin_key>
      3. Query parameter: ?token=<jwt> or ?key=<key> (useful for inline PDF tabs)
    """
    admin_key = config.ADMIN_API_KEY
    if not admin_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin API key is not configured on the server. Set ADMIN_API_KEY in your .env file.",
        )

    candidate = None
    if auth_header and auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
    elif key_header:
        candidate = key_header.strip()
    elif "token" in request.query_params:
        candidate = request.query_params["token"].strip()
    elif "key" in request.query_params:
        candidate = request.query_params["key"].strip()

    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing admin credentials. Provide Authorization: Bearer <token> or X-Admin-Key header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 1. Check if candidate is a valid signed JWT session token
    if verify_admin_token(candidate):
        return

    # 2. Fallback: check if candidate matches the static ADMIN_API_KEY (constant-time)
    if secrets.compare_digest(candidate.encode(), admin_key.encode()):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Invalid or expired admin credentials.",
    )
