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
        "id": "notice-20261006-001",
        "title": "End-Term Examination (ETE) Date-Sheet & Exam Clash Representation Window",
        "category": "Examination",
        "priority": "urgent",
        "summary": "Provisional Date-Sheet for Autumn 2026 ETE released on UMS. Submit exam clash & NPTEL conflict representations by 30 Oct.",
        "content": "The Provisional Date-Sheet for Autumn Term 2026 Theory & ETP End-Term Examinations has been published on UMS. Students facing course-level date clashes, two exams in consecutive slots, or collisions with registered NPTEL/Swayam certification exams can submit representations directly through the UMS Date-Sheet Clash Portal without filing individual RMS tickets. The representation window remains active until 30th October 2026, 5:00 PM.",
        "target_audience": "All Regular & Backlog Students",
        "affected_audience": "All Regular & Backlog Students",
        "intercept_rms": True,
        "rms_category": "Examination",
        "date_posted": "2026-10-06T09:00:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
    },
    {
        "id": "notice-20261006-002",
        "title": "Duty Leave (DL) Submission Window & 75% Attendance Verification",
        "category": "Academic & Attendance",
        "priority": "important",
        "summary": "Submit faculty-endorsed duty leave proofs for One India, Hackathons, and Sports meets before 30 Oct for attendance credit.",
        "content": "Students who participated in university-approved events, Inter-University Sports meets, One India / Youth Vibe rehearsals, or national hackathons between August and October 2026 must ensure their faculty mentors have verified their Duty Leaves on UMS. All pending physical certificates and mentor endorsements will be processed automatically into student attendance records by the Academic Deanery. Attendance records will lock for ETE hall tickets on 30th October 2026.",
        "target_audience": "All Enrolled Students",
        "affected_audience": "All Enrolled Students",
        "intercept_rms": True,
        "rms_category": "Academics",
        "date_posted": "2026-10-06T09:30:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
    },
    {
        "id": "notice-20261006-003",
        "title": "Even-Semester Fee Schedule & Merit Scholarship Auto-Deduction",
        "category": "Fees & Accounts",
        "priority": "urgent",
        "summary": "Standard fee portal open without late fee until 30 Oct. LPUNEST and Sports merit scholarships auto-adjusted.",
        "content": "The Accounts Division has opened the early-bird fee payment window for the upcoming semester. Merit-based scholarship rebates (LPUNEST, Sports, and Board Topper schemes) have been auto-adjusted against the gross tuition invoice on UMS Account Statement. Students availing education bank loans may download official demand letters directly from UMS >> Fee Statements >> Bank Loan Clearance. Zero late-fine window is valid till 30th October 2026.",
        "target_audience": "All Enrolled Students",
        "affected_audience": "All Enrolled Students",
        "intercept_rms": True,
        "rms_category": "Fee and Accounts",
        "date_posted": "2026-10-06T10:00:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
    },
    {
        "id": "notice-20261006-004",
        "title": "Reappear / Re-evaluation & Scrutiny Result Declaration Window",
        "category": "Examination",
        "priority": "important",
        "summary": "Scrutiny & Re-evaluation results for Summer Term / Supplementary exams updated on UMS Grade Card.",
        "content": "Re-evaluation and scrutiny outcomes for Summer Term and Special Supplementary examinations are being progressively updated on the UMS Grade Card. Grade upgrades will automatically sync to your CGPA and prerequisite clearances within 48 hours of evaluation committee approval. Reappear fee refunds for upgraded passing grades are scheduled for automatic credit by 30th October 2026.",
        "target_audience": "Students who applied for Re-evaluation / Scrutiny",
        "affected_audience": "Students who applied for Re-evaluation / Scrutiny",
        "intercept_rms": True,
        "rms_category": "Examination",
        "date_posted": "2026-10-06T10:30:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
    },
    {
        "id": "notice-20261006-005",
        "title": "Hostel Autumn Break Mess Rebate Registration & Winter Care Schedule",
        "category": "Hostel & Mess",
        "priority": "info",
        "summary": "Apply on UMS Hostel Portal for mess rebate during October recess. Geyser maintenance ongoing across BH & GH.",
        "content": "Hostel residents proceeding on approved leave for more than 7 consecutive days during the upcoming autumn recess are eligible for automatic mess fee rebate. Register your biometric gate-pass departure on the UMS Hostel module prior to check-out. Routine electrical inspection, solar geyser maintenance, and pest control will be carried out block-wise across BH-1 through BH-8 and GH-1 through GH-7 through 30th October 2026.",
        "target_audience": "Hostel Residents (BH & GH)",
        "affected_audience": "Hostel Residents (BH & GH)",
        "intercept_rms": True,
        "rms_category": "Residential Services",
        "date_posted": "2026-10-06T11:00:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
    },
    {
        "id": "notice-20261006-006",
        "title": "Campus-Wide High-Speed Wi-Fi 6 Network Upgrade & Certificate Renewal",
        "category": "IT & Infrastructure",
        "priority": "info",
        "summary": "New Wi-Fi 6 APs deployed across Blocks 30-38 and Central Library. Re-authenticate via LPU-Student SSID.",
        "content": "The Division of Information Technology has deployed upgraded Wi-Fi 6 access points in Academic Blocks 30 through 38, UniMall, and Central Library. Students experiencing intermittent connectivity or MAC binding errors are advised to renew captive portal authentication at wifi.lpu.in or forget and reconnect to SSID 'LPU-Student'. Signal optimization and network load balancing are monitored 24/7 through 30th October 2026.",
        "target_audience": "All Students & Faculty",
        "affected_audience": "All Students & Faculty",
        "intercept_rms": True,
        "rms_category": "IT-Network/Internet/Wi-fi/UMS",
        "date_posted": "2026-10-06T11:30:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
    },
    {
        "id": "notice-20261006-007",
        "title": "Revised Evening Campus Shuttle & City Transportation Timings",
        "category": "Transportation",
        "priority": "info",
        "summary": "Additional evening shuttle runs deployed between Block 14, 38, BH-5, and Main Gate through 30 Oct.",
        "content": "In view of late evening lab sessions, placement mock drives, and library extended hours, dedicated internal electric shuttle services will operate continuously between Academic Block 34, Central Library, BH-5/6, and Main Gate until 10:30 PM daily. Day-scholar express buses connecting Jalandhar, Phagwara, and Ludhiana routes will follow the updated Autumn timetable listed on UMS Transportation Services until 30th October 2026.",
        "target_audience": "Day Scholars & Hostel Residents",
        "affected_audience": "Day Scholars & Hostel Residents",
        "intercept_rms": True,
        "rms_category": "Student Services",
        "date_posted": "2026-10-06T12:00:00+05:30",
        "active": True,
        "is_active": True,
        "expires_at": "2026-10-30T23:59:59+05:30"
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

