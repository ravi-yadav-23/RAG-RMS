"""
api/routes/notices.py — Public Campus Notice Board API for Students

Allows students to view today's live notices (active and not expired), ongoing
system maintenances, and campus announcements before logging an RMS ticket.
"""

from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from api.models import NoticeMatchRequest, NoticeEventRequest
from api.notices import get_notices, get_notice, get_notices_stats, get_live_notices, record_notice_event
from rag.notice_matcher import best_banner_notice, is_safety_report, related_notices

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
    Returns the single best live notice strong enough to show as a banner (or null),
    plus `related`: other live notices whose title / keywords mention the same topic
    (shown as a lighter list, e.g. a bare "attendance" lists the attendance notices).
    Safety reports (ragging, harassment, theft, emergencies) get neither.
    """
    text = f"{body.subject} {body.description}".strip()
    live = get_live_notices()
    notice = best_banner_notice(text, live)
    related = related_notices(text, live, exclude_ids=[notice["id"]] if notice else [])
    return {
        "status": "ok",
        "notice": notice,
        "related": related,
        "safety_report": is_safety_report(text),
    }


@router.post("/{notice_id}/events")
async def notice_event(notice_id: str, body: NoticeEventRequest):
    """
    Anonymous engagement event from the student page (shown / resolved / dismissed /
    filed_anyway). Powers the admin "tickets prevented" counts. No student data stored.
    """
    if not record_notice_event(notice_id, body.event, body.source):
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    return {"status": "ok"}


@router.get("/{notice_id}")
async def get_single_notice(notice_id: str):
    """Retrieve details of a single notice."""
    notice = get_notice(notice_id)
    if not notice:
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    return notice
