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
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_LOGS_DIR = Path(__file__).resolve().parents[1] / "logs"
_ANALYTICS_FILE = _LOGS_DIR / "query_analytics.jsonl"


def log_query_event(
    session_id: str,
    query: str,
    confidence: str,
    escalate: bool,
    sources: list[str],
    response_time_ms: float,
) -> None:
    """Asynchronously / safely append a query telemetry event to query_analytics.jsonl."""
    try:
        _LOGS_DIR.mkdir(parents=True, exist_ok=True)
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": session_id,
            "query": query.strip(),
            "confidence": confidence,
            "escalate": escalate,
            "sources": sources,
            "response_time_ms": round(response_time_ms, 2),
        }
        with open(_ANALYTICS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    except Exception as exc:
        logger.warning("[ANALYTICS] Could not write telemetry event: %s", exc)


def get_analytics_summary(limit: int = 1000) -> dict:
    """
    Compute real-time summary analytics from recent query logs:
      - Total queries
      - Confidence breakdown (high, medium, low)
      - Escalation rate
      - Top Knowledge Gaps (queries that scored low confidence or escalated)
      - Most cited sources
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

    try:
        with open(_ANALYTICS_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()

        for line in lines[-limit:]:
            line_str = line.strip()
            if not line_str:
                continue
            try:
                event = json.loads(line_str)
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

    return {
        "total_queries": total,
        "escalation_rate_percent": round(escalation_rate, 1),
        "confidence_breakdown": confidence_counts,
        "knowledge_gaps": knowledge_gaps[-10:],  # 10 most recent ungrounded queries
        "top_sources_cited": [{"doc": s[0], "count": s[1]} for s in sorted_sources],
        "recent_logs": recent_events[-15:],
    }
