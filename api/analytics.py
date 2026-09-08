"""
api/analytics.py — Query analytics and Knowledge Gap tracking

Logs anonymized telemetry of student questions to disk:
  - Query text & timestamp
  - Confidence rating (high / medium / low)
  - Escalation trigger (True / False)
  - Documents cited (Sources)
  - Response time (ms)

Provides aggregated metrics for university administrators to identify:
  1. Knowledge Gaps (frequent questions with LOW confidence -> missing documents)
  2. Escalation rates across departments
  3. Top queried topics
"""

import json
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

_LOGS_DIR = Path(__file__).resolve().parents[1] / "logs"
_ANALYTICS_FILE = _LOGS_DIR / "query_analytics.jsonl"
_AUTO_RESOLVED_FILE = _LOGS_DIR / "auto_resolved.jsonl"


def log_query_event(
    session_id: str,
    query: str,
    confidence: str,
    escalate: bool,
    sources: list[str],
    response_time_ms: float,
    retrieved_snippets: list[str] = None,
) -> None:
    """Asynchronously / safely append a query telemetry event to query_analytics.jsonl."""
    try:
        _LOGS_DIR.mkdir(parents=True, exist_ok=True)
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": "chat_query",
            "session_id": session_id,
            "query": query.strip(),
            "confidence": confidence,
            "escalate": escalate,
            "sources": sources,
            "response_time_ms": round(response_time_ms, 2),
            "retrieved_snippets": retrieved_snippets or [],
        }
        with open(_ANALYTICS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    except Exception as exc:
        logger.warning("[ANALYTICS] Could not write telemetry event: %s", exc)


def log_deflection_event(
    subject: str,
    category: str,
    confidence: str,
    deflected: bool,
) -> None:
    """Log deflection outcome (resolved by AI vs ticket submitted to RMS)."""
    try:
        _LOGS_DIR.mkdir(parents=True, exist_ok=True)
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": "deflection_event",
            "subject": subject.strip() if subject else "",
            "category": category.strip() if category else "",
            "confidence": confidence,
            "deflected": deflected,
        }
        with open(_ANALYTICS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
        logger.info("[ANALYTICS] Deflection event recorded: deflected=%s | category=%s", deflected, category)
    except Exception as exc:
        logger.warning("[ANALYTICS] Could not write deflection event: %s", exc)


def save_auto_resolved_record(
    student_id: str,
    student_name: str,
    subject: str,
    description: str,
    ai_answer: str,
    confidence: str = "high",
    category_path: str = "",
    sources: list[str] = None,
) -> dict:
    """
    Save an immutable auto-resolution audit record to logs/auto_resolved.jsonl.
    Generates a unique Resolution ID (AR-YYYY-XXXXXXXX) that serves as proof of guidance
    if the student later approaches DSR (Division of Student Relationship).
    """
    import random
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)

    year = datetime.now(timezone.utc).year
    rand_num = random.randint(10000000, 99999999)
    resolution_id = f"AR-{year}-{rand_num}"
    timestamp = datetime.now(timezone.utc).isoformat()

    record = {
        "resolution_id": resolution_id,
        "timestamp": timestamp,
        "student_id": (student_id or "22BCS1014").strip(),
        "student_name": (student_name or "Student").strip(),
        "category_path": category_path.strip() if category_path else "",
        "subject": subject.strip(),
        "description": description.strip() if description else "",
        "ai_answer": ai_answer.strip(),
        "confidence": confidence,
        "sources": sources or [],
    }

    try:
        with open(_AUTO_RESOLVED_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        logger.info("[AUTO_RESOLVED] Stored resolution audit record %s for student %s", resolution_id, record["student_id"])
    except Exception as exc:
        logger.error("[AUTO_RESOLVED] Failed to save audit record: %s", exc)
        raise exc

    # Also record standard deflection telemetry
    log_deflection_event(
        subject=subject,
        category=category_path,
        confidence=confidence,
        deflected=True,
    )

    return record


def get_auto_resolved_records(student_id: str = None, limit: int = 100) -> list[dict]:
    """
    Retrieve auto-resolved audit records (most recent first).
    If student_id is provided, filters for that specific student.
    """
    if not _AUTO_RESOLVED_FILE.exists():
        return []

    records = []
    try:
        with open(_AUTO_RESOLVED_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()

        # Read in reverse chronological order
        for line in reversed(lines):
            line_str = line.strip()
            if not line_str:
                continue
            try:
                item = json.loads(line_str)
                if student_id:
                    if item.get("student_id", "").upper() != student_id.strip().upper():
                        continue
                records.append(item)
                if len(records) >= limit:
                    break
            except json.JSONDecodeError:
                continue
    except Exception as exc:
        logger.warning("[AUTO_RESOLVED] Error reading auto_resolved logs: %s", exc)

    return records


def get_auto_resolved_by_id(resolution_id: str) -> dict | None:
    """Retrieve a single resolution record by its unique audit ID."""
    if not _AUTO_RESOLVED_FILE.exists():
        return None

    target_id = resolution_id.strip().upper()
    try:
        with open(_AUTO_RESOLVED_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if not line_str:
                    continue
                try:
                    item = json.loads(line_str)
                    if item.get("resolution_id", "").upper() == target_id:
                        return item
                except json.JSONDecodeError:
                    continue
    except Exception as exc:
        logger.warning("[AUTO_RESOLVED] Error searching for resolution %s: %s", resolution_id, exc)

    return None



def get_analytics_summary(limit: int = 1000, days: int = None) -> dict:
    """
    Compute real-time summary analytics from recent query logs:
      - Total queries
      - Confidence breakdown (high, medium, low)
      - Escalation rate
      - Top Knowledge Gaps (queries that scored low confidence or escalated)
      - Most cited sources
    Optionally filter to only events from the past `days` days.
    """
    if not _ANALYTICS_FILE.exists():
        return {
            "total_queries": 0,
            "escalation_rate_percent": 0.0,
            "confidence_breakdown": {"high": 0, "medium": 0, "low": 0},
            "knowledge_gaps": [],
            "top_sources_cited": [],
            "recent_logs": [],
        }

    total = 0
    escalated_count = 0
    confidence_counts = {"high": 0, "medium": 0, "low": 0}
    knowledge_gaps = []
    source_counts = {}
    recent_events = []

    cutoff = None
    if days is not None and days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    try:
        with open(_ANALYTICS_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()

        for line in lines[-limit:]:
            line_str = line.strip()
            if not line_str:
                continue
            try:
                event = json.loads(line_str)
                if cutoff:
                    ts_str = event.get("timestamp", "")
                    if ts_str:
                        try:
                            ev_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                            if ev_dt.tzinfo is None:
                                ev_dt = ev_dt.replace(tzinfo=timezone.utc)
                            if ev_dt < cutoff:
                                continue
                        except Exception:
                            pass

                total += 1
                conf = event.get("confidence", "low")
                confidence_counts[conf] = confidence_counts.get(conf, 0) + 1

                if event.get("escalate", False):
                    escalated_count += 1

                # If low confidence or escalated -> track as potential knowledge gap
                if conf == "low" or event.get("escalate", False):
                    knowledge_gaps.append({
                        "query": event.get("query", ""),
                        "timestamp": event.get("timestamp", ""),
                        "confidence": conf,
                        "session_id": event.get("session_id", ""),
                        "escalate": event.get("escalate", False),
                        "sources": event.get("sources", []),
                        "response_time_ms": event.get("response_time_ms", 0),
                        "category": event.get("category", ""),
                        "retrieved_snippets": event.get("retrieved_snippets", []),
                    })

                for src in event.get("sources", []):
                    source_counts[src] = source_counts.get(src, 0) + 1

                recent_events.append(event)
            except json.JSONDecodeError:
                continue

    except Exception as exc:
        logger.warning("[ANALYTICS] Error reading analytics log: %s", exc)

    escalation_rate = (escalated_count / total * 100) if total > 0 else 0.0
    sorted_sources = sorted(source_counts.items(), key=lambda x: x[1], reverse=True)[:5]

    # Aggregate daily trends by date
    daily_map = {}
    for event in recent_events:
        ts = event.get("timestamp", "")
        if not ts:
            continue
        date_key = ts[:10]  # YYYY-MM-DD
        if date_key not in daily_map:
            daily_map[date_key] = {"date": date_key, "high": 0, "medium": 0, "low": 0, "total": 0}
        c = event.get("confidence", "low")
        if c in ("high", "medium", "low"):
            daily_map[date_key][c] += 1
        daily_map[date_key]["total"] += 1

    daily_trends = sorted(daily_map.values(), key=lambda x: x["date"])

    return {
        "total_queries": total,
        "escalation_rate_percent": round(escalation_rate, 1),
        "confidence_breakdown": confidence_counts,
        "knowledge_gaps": knowledge_gaps[-10:],  # 10 most recent ungrounded queries
        "top_sources_cited": [{"doc": s[0], "count": s[1]} for s in sorted_sources],
        "daily_trends": daily_trends,
        "recent_logs": recent_events[-15:],
    }
