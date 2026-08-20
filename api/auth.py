"""
api/auth.py — Authentication & authorization utilities.

Admin endpoints (ingest, reset, stats) require an API key passed
via the  X-Admin-Key  HTTP header.

Usage in a route:

    from api.auth import require_admin_key
    from fastapi import Depends

    @router.post("/ingest")
    async def ingest(request: IngestRequest, _: None = Depends(require_admin_key)):
        ...

Configuration:
    Set  ADMIN_API_KEY  in your .env file.
    If not set the app starts in open mode and logs a loud warning — useful
    for local development only, never acceptable in production.
"""

import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

import config

# The header name clients must send
_API_KEY_HEADER = APIKeyHeader(name="X-Admin-Key", auto_error=False)


def require_admin_key(key: str | None = Security(_API_KEY_HEADER)) -> None:
    """
    FastAPI dependency: enforces admin API key on protected routes.

    Raises HTTP 401 if the key is missing or wrong.
    Raises HTTP 503 if ADMIN_API_KEY is not configured (safety net).
    """
    admin_key = config.ADMIN_API_KEY

    # Loudly refuse to work without a configured key in any mode
    if not admin_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Admin API key is not configured on the server. "
                "Set ADMIN_API_KEY in your .env file."
            ),
        )

    if not key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Admin-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    # Constant-time comparison to prevent timing attacks
    if not secrets.compare_digest(key.encode(), admin_key.encode()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid admin key.",
        )
