"""
rag/gemini_keys.py — pool of Gemini API keys with automatic failover.

Configure in .env (comma-separated; GEMINI_API_KEY is included too):
    GEMINI_API_KEYS=key_one,key_two,key_three

How it works
  * Requests are spread round-robin over the keys.
  * A key that returns 429 (quota / rate limit) is rested for the delay Google
    asks for ("retry in 12s"), or 1 hour for a per-day quota, and the SAME request
    is retried immediately on the next key.
  * A key Google rejects (invalid, revoked, API disabled) is rested for 1 hour.
  * Each key has its own client object, so concurrent requests never share or
    overwrite each other's key (genai.configure() is global and would race).
  * Keys are never logged — only their position ("key #2").
"""

import logging
import re
import threading
import time
from typing import Callable, Optional, TypeVar

import config

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_RATE_LIMIT_REST = 60.0     # seconds, when Google gives no retry delay
_DAILY_QUOTA_REST = 3600.0          # per-day quota exhausted: try again in an hour
_BAD_KEY_REST = 3600.0              # invalid / revoked key


class NoGeminiKeyError(RuntimeError):
    """No API key is configured."""


class _KeyPool:
    def __init__(self, keys: list[str]):
        self._keys = keys
        self._rest_until = [0.0] * len(keys)
        self._clients: dict[int, object] = {}
        self._next = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._keys)

    def acquire(self, exclude: set[int]) -> int:
        """Next usable key index (round-robin), skipping resting keys and `exclude`."""
        with self._lock:
            now = time.monotonic()
            n = len(self._keys)
            for step in range(n):
                idx = (self._next + step) % n
                if idx not in exclude and self._rest_until[idx] <= now:
                    self._next = (idx + 1) % n
                    return idx
            # Every key is resting: use the one that becomes free soonest
            candidates = [i for i in range(n) if i not in exclude] or list(range(n))
            return min(candidates, key=lambda i: self._rest_until[i])

    def rest(self, idx: int, seconds: float, reason: str) -> None:
        with self._lock:
            self._rest_until[idx] = time.monotonic() + seconds
        logger.warning("[GEMINI-KEYS] key #%d resting %.0fs (%s); %d/%d keys available",
                       idx + 1, seconds, reason, self.available(), len(self._keys))

    def available(self) -> int:
        now = time.monotonic()
        return sum(1 for t in self._rest_until if t <= now)

    def client(self, idx: int):
        """Per-key GenerativeServiceClient (cached)."""
        with self._lock:
            if idx not in self._clients:
                from google.ai import generativelanguage as glm
                self._clients[idx] = glm.GenerativeServiceClient(
                    client_options={"api_key": self._keys[idx]}
                )
            return self._clients[idx]


def _load_keys() -> list[str]:
    raw = [config.GEMINI_API_KEY] + (config.GEMINI_API_KEYS or [])
    keys: list[str] = []
    for k in raw:
        k = (k or "").strip()
        if k and k != "your_gemini_api_key_here" and k not in keys:
            keys.append(k)
    return keys


_pool: Optional[_KeyPool] = None
_pool_lock = threading.Lock()


def _get_pool() -> _KeyPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                keys = _load_keys()
                if not keys:
                    raise NoGeminiKeyError("No Gemini API key configured (GEMINI_API_KEY / GEMINI_API_KEYS).")
                _pool = _KeyPool(keys)
                logger.info("[GEMINI-KEYS] %d API key(s) in rotation.", len(keys))
    return _pool


def key_count() -> int:
    try:
        return len(_get_pool())
    except NoGeminiKeyError:
        return 0


def _retry_delay(exc: Exception) -> float:
    text = str(exc)
    if "PerDay" in text or "per day" in text.lower():
        return _DAILY_QUOTA_REST
    m = re.search(r"retry in ([\d.]+)\s*s", text, re.IGNORECASE) or re.search(r"seconds:\s*(\d+)", text)
    if m:
        return min(max(float(m.group(1)) + 1.0, 5.0), _DAILY_QUOTA_REST)
    return _DEFAULT_RATE_LIMIT_REST


def _classify(exc: Exception) -> str:
    """'rate' (try another key), 'bad_key' (rest key, try another) or 'other' (give up)."""
    name = type(exc).__name__
    text = str(exc)
    if name in ("ResourceExhausted", "TooManyRequests") or " 429 " in f" {text} ":
        return "rate"
    if name in ("PermissionDenied", "Unauthenticated") or "API_KEY_INVALID" in text or "API key not valid" in text \
            or "API key expired" in text:
        return "bad_key"
    return "other"


def call_with_key_rotation(fn: Callable[[object], T], label: str = "gemini") -> T:
    """
    Run `fn(client)` with a GenerativeServiceClient for one key. On a rate-limit or
    bad-key error, rest that key and retry the same call on the next key (each key
    tried at most once per call). Other errors are raised immediately.
    """
    pool = _get_pool()
    tried: set[int] = set()
    last_exc: Optional[Exception] = None
    for _ in range(len(pool)):
        idx = pool.acquire(exclude=tried)
        if idx in tried:
            break
        tried.add(idx)
        try:
            return fn(pool.client(idx))
        except Exception as exc:
            kind = _classify(exc)
            if kind == "rate":
                pool.rest(idx, _retry_delay(exc), f"{label}: rate limit / quota")
            elif kind == "bad_key":
                pool.rest(idx, _BAD_KEY_REST, f"{label}: key rejected ({type(exc).__name__})")
            else:
                raise
            last_exc = exc
    assert last_exc is not None
    raise last_exc
