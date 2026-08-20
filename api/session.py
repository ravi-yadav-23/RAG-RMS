"""
api/session.py

In-memory conversation session store.

Each session maintains the last N message pairs (user + assistant)
as rolling context for multi-turn conversations.

This is intentionally simple for Stage 1.
Stage 2 can replace this with Redis or a database session store.
"""

import sys
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config


# ─────────────────────────────────────────────────────────────────────────────
# Session store
# ─────────────────────────────────────────────────────────────────────────────

class SessionStore:
    """
    Thread-safe in-memory session store.

    Stores: {session_id: {"history": [...], "last_active": datetime}}
    Auto-expires sessions inactive for SESSION_TTL_HOURS.
    """
    SESSION_TTL_HOURS = 2   # sessions expire after 2 hours of inactivity

    def __init__(self):
        self._store: dict = defaultdict(lambda: {"history": [], "last_active": datetime.now()})
        self._lock = Lock()

    def get_history(self, session_id: str) -> list[dict]:
        """
        Get conversation history for a session.
        Returns list of {role: "user"/"assistant", content: str}.
        """
        with self._lock:
            self._touch(session_id)
            return list(self._store[session_id]["history"])

    def add_turn(self, session_id: str, user_message: str, assistant_message: str) -> None:
        """
        Add a user + assistant message pair to the session.
        Automatically trims to the last N pairs.
        """
        with self._lock:
            history = self._store[session_id]["history"]
            history.append({"role": "user",      "content": user_message})
            history.append({"role": "assistant",  "content": assistant_message})

            # Keep only the last SESSION_MEMORY_PAIRS * 2 messages
            max_messages = config.SESSION_MEMORY_PAIRS * 2
            if len(history) > max_messages:
                self._store[session_id]["history"] = history[-max_messages:]

            self._touch(session_id)

    def clear(self, session_id: str) -> bool:
        """Clear a session. Returns True if it existed."""
        with self._lock:
            if session_id in self._store:
                del self._store[session_id]
                return True
            return False

    def cleanup_expired(self) -> int:
        """Remove sessions that have been inactive beyond TTL. Returns count removed."""
        with self._lock:
            cutoff = datetime.now() - timedelta(hours=self.SESSION_TTL_HOURS)
            expired = [sid for sid, data in self._store.items()
                       if data["last_active"] < cutoff]
            for sid in expired:
                del self._store[sid]
            return len(expired)

    def session_count(self) -> int:
        with self._lock:
            return len(self._store)

    def _touch(self, session_id: str) -> None:
        """Update last-active timestamp (must be called under lock)."""
        self._store[session_id]["last_active"] = datetime.now()


# Global singleton
session_store = SessionStore()
