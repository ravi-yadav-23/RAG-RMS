"""
api/routes/notices.py — Public Campus Notice Board API for Students

Allows students to view today's live notices (active and not expired), ongoing
system maintenances, and campus announcements before logging an RMS ticket.
"""

from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from api.models import NoticeMatchRequest
from api.notices import get_notices, get_notice, get_notices_stats, get_live_notices
from rag.notice_matcher import best_banner_notice, is_safety_report

router = APIRouter(prefix="/api/notices", tags=["Notice Board"])


@router.get("")
async def list_public_notices(
    active_only: bool = Query(True, description="Only return live notices (active and not expired)"),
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


@router.post("/match")
async def match_notice(body: NoticeMatchRequest):
    """
    Live notice check while the student types the RMS subject/description.
    Returns the single best live notice strong enough to show as a banner, or null.
    Safety reports (ragging, harassment, theft, emergencies) never get a banner.
    """
    text = f"{body.subject} {body.description}".strip()
    notice = best_banner_notice(text, get_live_notices())
    return {
        "status": "ok",
        "notice": notice,
        "safety_report": is_safety_report(text),
    }


@router.get("/{notice_id}")
async def get_single_notice(notice_id: str):
    """Retrieve details of a single notice."""
    notice = get_notice(notice_id)
    if not notice:
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    return notice
