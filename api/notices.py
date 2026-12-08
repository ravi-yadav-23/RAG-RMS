"""
api/notices.py — Campus Notice Board Manager & Persistence

Manages active campus notices, maintenance announcements, and known operational issues.
Students can view these before filing an RMS ticket to prevent duplicate tickets
for issues the university is already actively addressing.
"""

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_LOGS_DIR = _PROJECT_ROOT / "logs"
_NOTICES_FILE = _LOGS_DIR / "notices.json"
_EVENTS_FILE = _LOGS_DIR / "notice_events.jsonl"
_LOCK = threading.Lock()
_EVENTS_LOCK = threading.Lock()

# Anonymous engagement events sent by the student page (no student identity stored):
#   shown        — the notice was displayed to a student (typing banner, AI answer, department list)
#   resolved     — the student clicked "This solves my issue": an RMS ticket prevented
#   dismissed    — the student clicked "Not my issue"
#   filed_anyway — the student prepared an RMS request while this notice was displayed
NOTICE_EVENTS = ("shown", "resolved", "dismissed", "filed_anyway")
NOTICE_EVENT_SOURCES = ("banner", "answer", "department")

# LPU is in India: date-only or timezone-less expiry values are read as IST.
_IST = timezone(timedelta(hours=5, minutes=30))


def parse_expiry(value) -> Optional[datetime]:
    """
    Parse a notice's expires_at into an aware datetime.
      ""/None            -> None (never expires)
      "2026-12-01"       -> 2026-12-01 23:59:59 IST (valid through that whole day)
      ISO with offset    -> as given;  ISO without offset -> IST
    Unparseable values are logged and treated as "never expires".
    """
    if not value or not str(value).strip():
        return None
    s = str(value).strip()
    try:
        if len(s) == 10:  # YYYY-MM-DD from the admin date picker
            d = datetime.strptime(s, "%Y-%m-%d")
            return d.replace(hour=23, minute=59, second=59, tzinfo=_IST)
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=_IST)
    except ValueError:
        logger.warning("[NOTICES] Unparseable expires_at %r — treating as no expiry.", value)
        return None


def is_expired(notice: dict, now: Optional[datetime] = None) -> bool:
    expiry = parse_expiry(notice.get("expires_at"))
    return bool(expiry and expiry < (now or datetime.now(timezone.utc)))


def _clean_keywords(raw) -> list[str]:
    """Accept a list or comma-separated string; return trimmed, de-duplicated keywords."""
    if not raw:
        return []
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    out, seen = [], set()
    for k in items:
        k = str(k).strip()
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k[:40])
    return out[:20]

_DEFAULT_NOTICES = [   {   'id': 'notice-20261201-018',
        'title': 'Capstone Project & Internship Report Submission Deadline',
        'category': 'Academic & Attendance',
        'priority': 'important',
        'summary': 'Final-year capstone and summer internship reports must be uploaded on UMS by '
                   '16 Dec, followed by viva.',
        'content': 'Final-year students must upload their capstone project report and summer '
                   'internship report (with the company certificate) on UMS > Academics > '
                   'Project/Internship by 16 December 2026. The plagiarism report must show less '
                   'than 15% similarity. Viva-voce will be held from 18 to 22 December 2026; the '
                   'schedule will be shared by the department. Late uploads will be evaluated only '
                   'with HOD approval.',
        'target_audience': 'Final-Year Students',
        'affected_audience': 'Final-Year Students',
        'intercept_rms': True,
        'rms_category': 'Academics',
        'keywords': [   'capstone',
                        'project report',
                        'internship report',
                        'viva',
                        'plagiarism report'],
        'date_posted': '2026-12-01T04:28:55.104530+00:00',
        'created_at': '2026-12-01T04:28:55.104530+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-017',
        'title': 'Make-Up Classes & Extra Lectures Schedule (5–13 Dec)',
        'category': 'Academic & Attendance',
        'priority': 'info',
        'summary': 'Make-up classes for lectures lost to holidays and events run 5–13 Dec, '
                   'including Saturdays. Timetable is on UMS.',
        'content': 'To cover lectures lost to holidays and university events, make-up classes will '
                   'be held from 5 to 13 December 2026, including Saturdays. The updated timetable '
                   'is on UMS > Academics > Time Table. Attendance in make-up classes counts '
                   'toward the 75% requirement. Students with clashes between make-up classes '
                   'should inform their class coordinator.',
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Academics',
        'keywords': [   'make up class',
                        'makeup class',
                        'extra class',
                        'extra lecture',
                        'timetable clash'],
        'date_posted': '2026-12-01T04:28:55.081903+00:00',
        'created_at': '2026-12-01T04:28:55.081903+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-016',
        'title': 'Attendance Shortage List & Condonation Requests',
        'category': 'Academic & Attendance',
        'priority': 'urgent',
        'summary': 'Students below 75% attendance are listed on UMS. Medical condonation requests '
                   'must reach the HOD by 14 Dec.',
        'content': 'The list of students below the 75% attendance requirement for the Autumn Term '
                   '2026 is available on UMS > Academics > Attendance. Students with a genuine '
                   'medical reason may apply for condonation with a medical certificate attested '
                   'by the University Hospital, through their Head of Department, by 14 December '
                   '2026. Students not cleared will be detained from the related ETE and must '
                   're-register the course.',
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Academics',
        'keywords': [   'attendance shortage',
                        'short attendance',
                        'condonation',
                        'detained',
                        'medical certificate'],
        'date_posted': '2026-12-01T04:28:55.058434+00:00',
        'created_at': '2026-12-01T04:28:55.058434+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-015',
        'title': 'CA Marks Display & Discrepancy Window',
        'category': 'Academic & Attendance',
        'priority': 'important',
        'summary': 'Final Continuous Assessment (CA) marks are visible on UMS. Report missing or '
                   'wrong CA marks to your course faculty by 12 Dec.',
        'content': 'Final Continuous Assessment (CA) marks for the Autumn Term 2026 are now '
                   'displayed on UMS > Academics > Marks. Students who find missing, wrong or zero '
                   'marks for a CA, quiz or assignment must raise it with the course faculty, with '
                   'proof of submission, by 12 December 2026. Marks will be frozen and sent to the '
                   'Examination Cell after this date and cannot be changed later.',
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Academics',
        'keywords': [   'CA marks',
                        'continuous assessment',
                        'marks not uploaded',
                        'wrong marks',
                        'assignment marks'],
        'date_posted': '2026-12-01T04:28:55.036323+00:00',
        'created_at': '2026-12-01T04:28:55.036323+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-014',
        'title': 'Even-Semester (Jan 2027) Course Registration & Elective Selection',
        'category': 'Academic & Attendance',
        'priority': 'urgent',
        'summary': 'Course registration and open/departmental elective selection for Jan 2027 is '
                   'open on UMS until 18 Dec.',
        'content': 'Course registration for the Even Semester starting January 2027 is open on UMS '
                   '> Academics > Course Registration until 18 December 2026. Students must choose '
                   'their open and departmental electives in the same window; seats are filled '
                   'first-come, first-served. Students with backlog courses must register them '
                   'before electives. If a course shows a prerequisite or seat-full error, contact '
                   "your Head of Department's office before 18 December.",
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Academics',
        'keywords': [   'course registration',
                        'elective selection',
                        'open elective',
                        'departmental elective',
                        'prerequisite error'],
        'date_posted': '2026-12-01T04:28:54.998866+00:00',
        'created_at': '2026-12-01T04:28:54.998866+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-013',
        'title': 'Winter Timings for Campus Shuttle & Day-Scholar Buses',
        'category': 'Transportation',
        'priority': 'info',
        'summary': 'From 1 Dec, the last campus shuttle leaves at 9:00 PM and day-scholar buses '
                   'depart 30 minutes earlier.',
        'content': 'Due to fog and early sunset, winter timings apply from 1 December 2026 to 31 '
                   'December 2026. The internal campus shuttle between the Main Gate, Central '
                   'Library, Block 34 and BH-5/6 will run until 9:00 PM. Day-scholar buses to '
                   'Jalandhar, Phagwara and Ludhiana will leave campus at 4:30 PM instead of 5:00 '
                   'PM. Updated route charts are available on UMS > Transport.',
        'target_audience': 'Day Scholars & Hostel Residents',
        'affected_audience': 'Day Scholars & Hostel Residents',
        'intercept_rms': True,
        'rms_category': 'Student Services',
        'keywords': ['shuttle', 'bus timing', 'day scholar bus', 'transport'],
        'date_posted': '2026-12-01T04:26:03.102682+00:00',
        'created_at': '2026-12-01T04:26:03.102682+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-012',
        'title': "Wi-Fi Maintenance in Boys' Hostels (BH-1 to BH-6)",
        'category': 'IT & Infrastructure',
        'priority': 'info',
        'summary': 'Night-time Wi-Fi maintenance in BH-1 to BH-6, 12 AM–4 AM until 20 Dec. Short '
                   'outages expected.',
        'content': "The Division of Information Technology is replacing access points in Boys' "
                   'Hostels BH-1 to BH-6. Wi-Fi in these blocks may be unavailable between 12:00 '
                   'AM and 4:00 AM until 20 December 2026. If the LPU-Student network does not '
                   'reconnect after maintenance, forget the network and log in again through the '
                   'captive portal. Outages outside the maintenance hours should be reported '
                   'through RMS with the room number.',
        'target_audience': 'Residents of BH-1 to BH-6',
        'affected_audience': 'Residents of BH-1 to BH-6',
        'intercept_rms': True,
        'rms_category': 'IT-Network/Internet/Wi-fi/UMS',
        'keywords': [   'wi-fi',
                        'wifi not working',
                        'LPU-Student',
                        'captive portal',
                        'hostel internet'],
        'date_posted': '2026-12-01T04:26:03.084074+00:00',
        'created_at': '2026-12-01T04:26:03.084074+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-011',
        'title': 'Even-Semester (Jan 2027) Fee Payment Window & Scholarship Adjustment',
        'category': 'Fees & Accounts',
        'priority': 'urgent',
        'summary': 'Pay even-semester fee without late fine until 31 Dec. Scholarships are already '
                   'deducted on the UMS fee statement.',
        'content': 'The Accounts Division has opened the fee payment window for the Even Semester '
                   'starting January 2027. Fees paid on or before 31 December 2026 attract no late '
                   'fine. LPUNEST, sports and board-topper scholarships have been auto-adjusted on '
                   'the UMS fee statement. Students paying through an education bank loan can '
                   'download the fee demand letter from UMS > Accounts. Scholarship mismatches '
                   'should be reported to the Accounts Division with the scholarship letter.',
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Fee and Accounts',
        'keywords': ['fee payment', 'late fine', 'scholarship', 'demand letter', 'bank loan'],
        'date_posted': '2026-12-01T04:26:03.061737+00:00',
        'created_at': '2026-12-01T04:26:03.061737+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-010',
        'title': 'Winter Vacation Hostel Leave & Mess Rebate Registration',
        'category': 'Hostel & Mess',
        'priority': 'important',
        'summary': 'Register hostel leave on UMS by 20 Dec for winter vacation. Leave of 7+ days '
                   'gets an automatic mess rebate.',
        'content': 'Hostel residents going home for the winter vacation (24 December 2026 to 4 '
                   'January 2027) must register their leave and biometric gate-pass departure on '
                   'the UMS Hostel module by 20 December 2026. Leave of more than 7 consecutive '
                   'days qualifies for an automatic mess fee rebate, credited to the UMS account '
                   'statement in January. Students staying back during the vacation will be '
                   'shifted to BH-2 and GH-3, where the mess stays open.',
        'target_audience': 'All Hostel Residents (BH & GH)',
        'affected_audience': 'All Hostel Residents (BH & GH)',
        'intercept_rms': True,
        'rms_category': 'Residential Services',
        'keywords': [   'mess rebate',
                        'winter vacation',
                        'hostel leave',
                        'gate pass',
                        'staying in hostel'],
        'date_posted': '2026-12-01T04:26:03.041954+00:00',
        'created_at': '2026-12-01T04:26:03.041954+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-009',
        'title': 'Duty Leave (DL) Final Approval Window Before Attendance Lock',
        'category': 'Academic & Attendance',
        'priority': 'important',
        'summary': 'Pending DLs for November events (SDMA, sports meets, hackathons, One India) '
                   'must be verified by mentors before 15 Dec.',
        'content': 'Students who took part in university-approved activities in November 2026, '
                   'including SDMA events, Inter-University sports meets, hackathons and One India '
                   '/ Youth Vibe rehearsals, must make sure their faculty mentor has approved the '
                   'Duty Leave on UMS. DLs not reflected in attendance should be reported to the '
                   'event coordinator with the participation certificate. Attendance for ETE '
                   'eligibility locks on 15 December 2026; DLs approved after this date will not '
                   'be counted.',
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Academics',
        'keywords': ['duty leave', 'DL', 'attendance not updated', 'SDMA', 'sports meet'],
        'date_posted': '2026-12-01T04:26:03.020124+00:00',
        'created_at': '2026-12-01T04:26:03.020124+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'},
    {   'id': 'notice-20261201-008',
        'title': 'End-Term Examination (ETE) December 2026: Hall Tickets & Final Date-Sheet',
        'category': 'Examination',
        'priority': 'urgent',
        'summary': 'Final ETE date-sheet is live on UMS. Download hall tickets from 8 Dec. Exam '
                   'clash requests close 10 Dec.',
        'content': 'The final date-sheet for the Autumn Term 2026 End-Term Examinations (ETE) has '
                   'been published on UMS. Hall tickets can be downloaded from 8 December 2026 and '
                   'are issued only to students meeting the 75% attendance requirement. Students '
                   'with two exams in the same slot or a clash with a registered NPTEL/Swayam exam '
                   'must submit a clash representation through UMS before 10 December 2026. Hall '
                   'ticket name or photo errors should be reported to the Examination Cell, Block '
                   '27, before 12 December.',
        'target_audience': 'All Enrolled Students',
        'affected_audience': 'All Enrolled Students',
        'intercept_rms': True,
        'rms_category': 'Examination',
        'keywords': ['hall ticket', 'admit card', 'date sheet', 'exam clash', 'NPTEL clash'],
        'date_posted': '2026-12-01T04:26:02.984499+00:00',
        'created_at': '2026-12-01T04:26:02.984499+00:00',
        'active': True,
        'is_active': True,
        'expires_at': '2026-12-31'}]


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

    item["keywords"] = _clean_keywords(item.get("keywords"))
    item["is_expired"] = is_expired(item)
    # "Live" = what students see and what the matcher / AI may use.
    item["is_live"] = is_act and not item["is_expired"]

    return item


def get_notices(active_only: bool = False, category: Optional[str] = None) -> list[dict]:
    """
    Retrieve notices, optionally filtered by category.
    active_only=True returns only LIVE notices: active AND not past expires_at.
    """
    with _LOCK:
        notices = [_normalize_notice(n) for n in _ensure_storage()]

    if active_only:
        notices = [n for n in notices if n["is_live"]]

    if category:
        cat_lower = category.strip().lower()
        notices = [n for n in notices if cat_lower in (n.get("category") or "").lower()]

    # Sort: Urgent first, then Important, then Info; newest first within a priority.
    # Two stable sorts: newest-first by date, then by priority.
    priority_order = {"urgent": 0, "important": 1, "info": 2}
    notices.sort(key=lambda n: str(n.get("created_at") or n.get("date_posted") or ""), reverse=True)
    notices.sort(key=lambda n: priority_order.get(str(n.get("priority", "info")).lower(), 3))
    return notices


def get_live_notices() -> list[dict]:
    """Active, unexpired notices — the only ones the matcher and the AI should ever see."""
    return get_notices(active_only=True)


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

        def _s(key: str, default: str = "") -> str:
            """String field that tolerates missing keys AND explicit nulls."""
            return (data.get(key) or default).strip()

        is_act_raw = data.get("is_active")
        if is_act_raw is None:
            is_act_raw = data.get("active")
        is_act = True if is_act_raw is None else bool(is_act_raw)

        summary_val = _s("summary")
        content_val = _s("content")
        if not summary_val and content_val:
            summary_val = content_val[:140]
        audience = _s("affected_audience") or _s("target_audience") or "All Students"

        new_notice = {
            "id": notice_id,
            "title": _s("title"),
            "category": _s("category", "General") or "General",
            "priority": (_s("priority", "important") or "important").lower(),
            "summary": summary_val,
            "content": content_val,
            "target_audience": audience,
            "affected_audience": audience,
            "intercept_rms": bool(data.get("intercept_rms", True)),
            "rms_category": (data.get("rms_category") or "").strip(),
            "keywords": _clean_keywords(data.get("keywords")),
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
                      "affected_audience", "intercept_rms", "rms_category"):
            if field in data and data[field] is not None:
                found[field] = data[field]

        # Keep both audience keys in sync (admin form sends affected_audience).
        if data.get("affected_audience"):
            found["target_audience"] = data["affected_audience"]

        if data.get("keywords") is not None:
            found["keywords"] = _clean_keywords(data["keywords"])

        # expires_at: "" or null explicitly sent = clear the expiry.
        if "expires_at" in data:
            found["expires_at"] = (data["expires_at"] or "").strip()

        if data.get("is_active") is not None:
            found["active"] = found["is_active"] = bool(data["is_active"])
        elif data.get("active") is not None:
            found["active"] = found["is_active"] = bool(data["active"])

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
    live = [n for n in notices if n["is_live"]]
    categories = sorted(list({n.get("category", "General") for n in notices if n.get("category")}))
    return {
        "total": total,
        "active": len(live),   # what students actually see (active AND unexpired)
        "expired": sum(1 for n in notices if n["is_active"] and n["is_expired"]),
        "urgent": sum(1 for n in live if str(n.get("priority")).lower() == "urgent"),
        "interceptors": sum(1 for n in live if n.get("intercept_rms")),
        "categories": categories,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Engagement events ("tickets prevented")
# ─────────────────────────────────────────────────────────────────────────────

def record_notice_event(notice_id: str, event: str, source: str = "banner") -> bool:
    """Append one anonymous engagement event. Returns False for unknown notices/events."""
    if event not in NOTICE_EVENTS or source not in NOTICE_EVENT_SOURCES:
        return False
    if not get_notice(notice_id):
        return False
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "notice_id": notice_id,
        "event": event,
        "source": source,
    }
    try:
        with _EVENTS_LOCK:
            _LOGS_DIR.mkdir(parents=True, exist_ok=True)
            with open(_EVENTS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        return True
    except Exception as exc:
        logger.warning("[NOTICES] Could not record notice event: %s", exc)
        return False


def get_notice_engagement() -> dict:
    """
    Per-notice event counts: {notice_id: {"shown": n, "resolved": n, "dismissed": n,
    "filed_anyway": n}} plus "_totals" across all notices.
    """
    counts: dict[str, dict[str, int]] = {}
    totals = {e: 0 for e in NOTICE_EVENTS}
    if _EVENTS_FILE.exists():
        try:
            with _EVENTS_LOCK, open(_EVENTS_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception as exc:
            logger.warning("[NOTICES] Could not read notice events: %s", exc)
            lines = []
        for line in lines:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            ev, nid = e.get("event"), e.get("notice_id")
            if ev not in totals or not nid:
                continue
            counts.setdefault(nid, {k: 0 for k in NOTICE_EVENTS})[ev] += 1
            totals[ev] += 1
    counts["_totals"] = totals
    return counts
