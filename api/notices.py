"""
api/notices.py — Campus Notice Board Manager & Persistence

Manages active campus notices, maintenance announcements, and known operational issues.
Students can view these before filing an RMS ticket to prevent duplicate tickets
for issues the university is already actively addressing.
"""

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_LOGS_DIR = _PROJECT_ROOT / "logs"
_NOTICES_FILE = _LOGS_DIR / "notices.json"
_LOCK = threading.Lock()

_DEFAULT_NOTICES = [
    {
        "id": "notice-20260924-001",
        "title": "UMS Fee Payment Gateway Scheduled Maintenance",
        "category": "Fee and Accounts",
        "priority": "urgent",
        "content": "The UMS online fee payment gateway is undergoing scheduled server optimization today between 2:00 PM and 5:30 PM. Payment confirmations and receipts may take up to 24 hours to reflect on your student dashboard. Please do NOT make duplicate payments or lodge RMS queries for pending fee updates during this maintenance window.",
        "target_audience": "All Students",
        "intercept_rms": True,
        "rms_category": "Fee and Accounts > Fee Accounts",
        "date_posted": "2026-09-24T09:00:00+05:30",
        "active": True,
        "expires_at": "2026-09-25T18:00:00+05:30"
    },
    {
        "id": "notice-20260924-002",
        "title": "Hostel Blocks 3 & 4 Maintenance & Hot Water Supply",
        "category": "Hostel Facilities",
        "priority": "important",
        "content": "Routine boiler inspection and pipeline maintenance is scheduled for BH-3 and BH-4 today from 1:30 PM to 4:30 PM. Hot water supply will be temporarily paused during this interval and fully operational by 5:00 PM. Alternate washing facilities are available on ground floor blocks.",
        "target_audience": "Hostel Residents (BH-3 & BH-4)",
        "intercept_rms": True,
        "rms_category": "Hostel Facilities > Maintenance Issues",
        "date_posted": "2026-09-24T10:15:00+05:30",
        "active": True,
        "expires_at": "2026-09-25T12:00:00+05:30"
    },
    {
        "id": "notice-20260924-003",
        "title": "Mid-Term Examination Seating Plan & Auto Duty Leave (DL)",
        "category": "Academics",
        "priority": "info",
        "content": "Mid-term examination seating plans have been published on UMS under Examination Services. Students who represented the university in official placement drives or state tournaments from 10th to 20th September have had their Duty Leaves (DL) automatically credited by the Deanery. No manual RMS application is required.",
        "target_audience": "All Enrolled Students",
        "intercept_rms": True,
        "rms_category": "Academics > Examination",
        "date_posted": "2026-09-24T11:30:00+05:30",
        "active": True,
        "expires_at": "2026-09-30T23:59:00+05:30"
    }
]


def _ensure_storage() -> list[dict]:
    """Ensure notices.json exists and return parsed notices."""
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)
    if not _NOTICES_FILE.exists():
        try:
            with open(_NOTICES_FILE, "w", encoding="utf-8") as f:
                json.dump(_DEFAULT_NOTICES, f, indent=2)
            return list(_DEFAULT_NOTICES)
        except Exception as exc:
            logger.warning("[NOTICES] Could not create initial notices file: %s", exc)
            return list(_DEFAULT_NOTICES)

    try:
        with open(_NOTICES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            return []
    except Exception as exc:
        logger.warning("[NOTICES] Could not read notices file: %s", exc)
        return []


def _save_notices(notices: list[dict]) -> None:
    """Save notices list to disk."""
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)
    with open(_NOTICES_FILE, "w", encoding="utf-8") as f:
        json.dump(notices, f, indent=2, ensure_ascii=False)


def _normalize_notice(n: dict) -> dict:
    """Ensure consistent keys across API models and frontend expectations."""
    item = dict(n)
    is_act = bool(item.get("is_active", item.get("active", True)))
    item["is_active"] = is_act
    item["active"] = is_act

    if "summary" not in item or not item["summary"]:
        content = item.get("content", "")
        item["summary"] = content[:140] + ("..." if len(content) > 140 else "") if content else item.get("title", "")

    if "created_at" not in item or not item["created_at"]:
        item["created_at"] = item.get("date_posted", datetime.now(timezone.utc).isoformat())

    if "affected_audience" not in item or not item["affected_audience"]:
        item["affected_audience"] = item.get("target_audience", "All Students")

    return item


def get_notices(active_only: bool = False, category: Optional[str] = None) -> list[dict]:
    """Retrieve notices, optionally filtered by active status or category."""
    with _LOCK:
        notices = [_normalize_notice(n) for n in _ensure_storage()]

    if active_only:
        notices = [n for n in notices if n.get("is_active", True) is not False]

    if category:
        cat_lower = category.strip().lower()
        notices = [n for n in notices if cat_lower in (n.get("category") or "").lower()]

    # Sort: Urgent first, then Important, then Info; then newest date first
    priority_order = {"urgent": 0, "important": 1, "info": 2}
    notices.sort(
        key=lambda n: (
            priority_order.get(str(n.get("priority", "info")).lower(), 3),
            str(n.get("created_at", n.get("date_posted", "")))
        ),
        reverse=False
    )
    return notices


def get_notice(notice_id: str) -> Optional[dict]:
    """Retrieve a single notice by ID."""
    with _LOCK:
        notices = _ensure_storage()
    for n in notices:
        if n.get("id") == notice_id:
            return _normalize_notice(n)
    return None


def create_notice(data: dict) -> dict:
    """Create a new notice and save to disk."""
    with _LOCK:
        notices = _ensure_storage()
        now_dt = datetime.now(timezone.utc)
        date_str = now_dt.strftime("%Y%m%d")
        seq = len(notices) + 1
        notice_id = f"notice-{date_str}-{seq:03d}"

        existing_ids = {n.get("id") for n in notices}
        while notice_id in existing_ids:
            seq += 1
            notice_id = f"notice-{date_str}-{seq:03d}"

        is_act = bool(data.get("is_active", data.get("active", True)))
        summary_val = data.get("summary", "").strip()
        content_val = data.get("content", "").strip()
        if not summary_val and content_val:
            summary_val = content_val[:140]

        new_notice = {
            "id": notice_id,
            "title": data.get("title", "").strip(),
            "category": data.get("category", "General").strip(),
            "priority": data.get("priority", "important").strip().lower(),
            "summary": summary_val,
            "content": content_val,
            "target_audience": data.get("affected_audience", data.get("target_audience", "All Students")).strip(),
            "affected_audience": data.get("affected_audience", data.get("target_audience", "All Students")).strip(),
            "intercept_rms": bool(data.get("intercept_rms", True)),
            "rms_category": data.get("rms_category", "").strip(),
            "date_posted": now_dt.isoformat(),
            "created_at": now_dt.isoformat(),
            "active": is_act,
            "is_active": is_act,
            "expires_at": data.get("expires_at", "").strip() if data.get("expires_at") else "",
        }
        notices.insert(0, new_notice)
        _save_notices(notices)
        logger.info("[NOTICES] Created notice: %s", notice_id)
        return _normalize_notice(new_notice)


def update_notice(notice_id: str, data: dict) -> Optional[dict]:
    """Update an existing notice."""
    with _LOCK:
        notices = _ensure_storage()
        found = None
        for n in notices:
            if n.get("id") == notice_id:
                found = n
                break
        if not found:
            return None

        for field in ("title", "category", "priority", "summary", "content", "target_audience",
                      "affected_audience", "intercept_rms", "rms_category", "active", "is_active", "expires_at"):
            if field in data and data[field] is not None:
                found[field] = data[field]

        if "is_active" in data:
            found["active"] = bool(data["is_active"])
            found["is_active"] = bool(data["is_active"])
        elif "active" in data:
            found["active"] = bool(data["active"])
            found["is_active"] = bool(data["active"])

        found["updated_at"] = datetime.now(timezone.utc).isoformat()
        _save_notices(notices)
        logger.info("[NOTICES] Updated notice: %s", notice_id)
        return _normalize_notice(found)


def delete_notice(notice_id: str) -> bool:
    """Delete a notice by ID."""
    with _LOCK:
        notices = _ensure_storage()
        orig_len = len(notices)
        notices = [n for n in notices if n.get("id") != notice_id]
        if len(notices) == orig_len:
            return False
        _save_notices(notices)
        logger.info("[NOTICES] Deleted notice: %s", notice_id)
        return True


def toggle_notice(notice_id: str) -> Optional[dict]:
    """Toggle active status of a notice."""
    with _LOCK:
        notices = _ensure_storage()
        found = None
        for n in notices:
            if n.get("id") == notice_id:
                found = n
                break
        if not found:
            return None

        current = bool(found.get("is_active", found.get("active", True)))
        new_val = not current
        found["active"] = new_val
        found["is_active"] = new_val
        found["updated_at"] = datetime.now(timezone.utc).isoformat()
        _save_notices(notices)
        logger.info("[NOTICES] Toggled notice %s to is_active=%s", notice_id, new_val)
        return _normalize_notice(found)


def get_notices_stats() -> dict:
    """Return summary statistics of notices."""
    with _LOCK:
        notices = [_normalize_notice(n) for n in _ensure_storage()]
    total = len(notices)
    active = sum(1 for n in notices if n.get("is_active", True))
    urgent = sum(1 for n in notices if n.get("is_active", True) and str(n.get("priority")).lower() == "urgent")
    intercept_count = sum(1 for n in notices if n.get("is_active", True) and n.get("intercept_rms"))
    categories = sorted(list({n.get("category", "General") for n in notices if n.get("category")}))
    return {
        "total": total,
        "active": active,
        "urgent": urgent,
        "interceptors": intercept_count,
        "categories": categories,
    }

