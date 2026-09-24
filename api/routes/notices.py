"""
api/routes/notices.py — Public Campus Notice Board API for Students

Allows students to view today's active notices, ongoing system maintenances,
and campus announcements before logging an RMS ticket.
"""

from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from api.notices import get_notices, get_notice, get_notices_stats

router = APIRouter(prefix="/api/notices", tags=["Notice Board"])


@router.get("")
async def list_public_notices(
    active_only: bool = Query(True, description="Only return active notices"),
    category: Optional[str] = Query(None, description="Filter by category"),
):
    """Retrieve campus notices for students."""
    notices = get_notices(active_only=active_only, category=category)
    stats = get_notices_stats()
    return {
        "status": "ok",
        "notices": notices,
        "count": len(notices),
        "total_active": stats["active"],
        "urgent_count": stats["urgent"],
    }


@router.get("/stats")
async def get_public_stats():
    """Retrieve high-level notice counts and categories."""
    return get_notices_stats()


@router.get("/{notice_id}")
async def get_single_notice(notice_id: str):
    """Retrieve details of a single notice."""
    notice = get_notice(notice_id)
    if not notice:
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    return notice
