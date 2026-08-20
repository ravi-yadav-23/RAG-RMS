"""
api/limiter.py — SlowAPI Rate Limiter instance & custom handlers.
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded


def get_client_identifier(request: Request) -> str:
    """
    Identify client by X-Forwarded-For, X-Student-Id, or remote IP address.
    """
    student_header = request.headers.get("X-Student-Id")
    if student_header and student_header.strip():
        return f"student_{student_header.strip()}"
    return get_remote_address(request)


# Central rate limiter instance
limiter = Limiter(key_func=get_client_identifier)


async def custom_rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """
    Custom 429 handler returning a friendly, student-focused message.
    """
    return JSONResponse(
        status_code=429,
        content={
            "detail": (
                "Daily query limit reached (10 questions per 24 hours). "
                "Your quota will reset automatically in 24 hours. "
                "For urgent assistance, please raise an RMS ticket or visit the Division of Student Relationship."
            ),
            "error_type": "rate_limit_exceeded",
            "retry_after": str(exc.detail),
        },
        headers={"Retry-After": str(exc.detail)},
    )
