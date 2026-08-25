"""
rag/reranker.py

Re-ranks the initial retrieval results using cross-encoder scoring,
then produces a calibrated confidence level.

Why reranking?
  Embedding-based retrieval (bi-encoder) is fast but approximate.
  A cross-encoder reads both query AND chunk together, giving a much
  more accurate relevance judgement — but it's too slow to run on all docs.

  Strategy: Retrieve top-8 hybrids, rerank with cross-encoder, keep top-3.

Model: cross-encoder/ms-marco-MiniLM-L-6-v2
  - Free, runs locally, ~90 MB
  - Outputs raw logits (range roughly -10 to +10)
  - We sigmoid-normalize to 0–1 for reliable thresholding

Confidence assessment uses TWO signals:
  1. sigmoid(top_logit)         — how confident the reranker is about #1
  2. score_gap = top – second   — how much better #1 is than #2

This is much better than a single raw logit threshold because the cross-
encoder logit distribution shifts with query domain.
"""

import logging
import math
import sys
from pathlib import Path
from threading import Lock
from typing import Optional


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Cross-encoder (lazy-loaded, thread-safe, downloaded once)
# ─────────────────────────────────────────────────────────────────────────────

_cross_encoder = None
_cross_encoder_lock = Lock()


def _get_cross_encoder():
    global _cross_encoder
    if _cross_encoder is None:
        with _cross_encoder_lock:
            if _cross_encoder is None:
                try:
                    from sentence_transformers import CrossEncoder
                    _cross_encoder = CrossEncoder(
                        "cross-encoder/ms-marco-MiniLM-L-6-v2",
                        max_length=512,
                    )
                    logger.info("[RERANKER] Cross-encoder loaded successfully.")
                except Exception as exc:
                    logger.warning("[RERANKER] Could not load cross-encoder: %s. Falling back to embedding scores.", exc)
                    _cross_encoder = "FAILED"
    return _cross_encoder



# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def rerank(
    query: str,
    chunks: list[dict],
    top_k: int = None,
    step_back_query: Optional[str] = None,
) -> list[dict]:
    """
    Re-rank `chunks` by cross-encoder relevance to `query` (and optionally `step_back_query`).

    Each input chunk must have a 'text' key.
    The returned list adds:
        rerank_score      : raw cross-encoder logit (or max between specific and step-back)
        rerank_score_norm : calibrated sigmoid-normalized score (0–1)
    Sorted by rerank_score (descending). Returns top_k items.
    """
    if not chunks:
        return []

    if top_k is None:
        top_k = config.TOP_K_RERANK

    encoder = _get_cross_encoder()

    if encoder == "FAILED":
        # Graceful degradation: sort by existing score, return top_k
        return sorted(chunks, key=lambda x: x.get("score", 0.0), reverse=True)[:top_k]

    pairs_query = [(query, chunk["text"]) for chunk in chunks]
    raw_scores_query = encoder.predict(pairs_query, show_progress_bar=False)

    if step_back_query and step_back_query.strip() != query.strip():
        pairs_sb = [(step_back_query, chunk["text"]) for chunk in chunks]
        raw_scores_sb = encoder.predict(pairs_sb, show_progress_bar=False)
        combined_raw = [
            max(float(s_q), float(s_sb))
            for s_q, s_sb in zip(raw_scores_query, raw_scores_sb)
        ]
    else:
        combined_raw = [float(s) for s in raw_scores_query]

    for chunk, raw in zip(chunks, combined_raw):
        chunk["rerank_score"]      = raw
        chunk["rerank_score_norm"] = _calibrated_sigmoid(raw)

    ranked = sorted(chunks, key=lambda x: x["rerank_score"], reverse=True)
    return ranked[:top_k]


def assess_confidence(chunks: list[dict]) -> str:
    """
    Determine confidence level from the top chunk's cross-encoder scores.

    Uses two signals:
      - calibrated sigmoid top score   (how good is the best match?)
      - score gap between #1 and #2    (how clear is the winner?)

    Returns: "high" | "medium" | "low"
    """
    if not chunks:
        return "low"

    top = chunks[0]

    # ── Cross-encoder path ────────────────────────────────────────────────────
    if "rerank_score_norm" in top:
        top_score = top["rerank_score_norm"]

        # Score gap: how decisively better is #1 vs #2?
        if len(chunks) > 1 and "rerank_score_norm" in chunks[1]:
            gap = top_score - chunks[1]["rerank_score_norm"]
        else:
            gap = 1.0   # Only one chunk — treat gap as large

        high_thresh   = getattr(config, "RERANK_HIGH_THRESHOLD",   0.72)
        medium_thresh = getattr(config, "RERANK_MEDIUM_THRESHOLD",  0.45)
        gap_thresh    = getattr(config, "RERANK_GAP_THRESHOLD",     0.10)

        # High confidence when top chunk score is strong (>= 0.72)
        # or when top score meets threshold with clear lead
        if top_score >= high_thresh:
            return "high"
        elif top_score >= (high_thresh - 0.05) and gap >= gap_thresh:
            return "high"
        elif top_score >= medium_thresh:
            return "medium"
        else:
            return "low"

    # ── Embedding cosine similarity fallback ──────────────────────────────────
    score = top.get("score", 0.0)
    if score >= config.HIGH_CONFIDENCE_THRESHOLD:
        return "high"
    elif score >= config.CONFIDENCE_THRESHOLD:
        return "medium"
    else:
        return "low"


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _calibrated_sigmoid(x: float) -> float:
    """
    Calibrated sigmoid for ms-marco-MiniLM logits:
    Maps ms-marco logit distribution (~[-12, +4]) smoothly to [0, 1].
    - Logit >= 0.0  -> >= 0.95 (High)
    - Logit == -4.0 -> ~0.78  (High)
    - Logit == -5.7 -> ~0.54  (Medium - topical policy match)
    - Logit <= -8.0 -> <= 0.27 (Low - ungrounded)
    """
    try:
        scaled = (x + 6.0) / 2.0
        return 1.0 / (1.0 + math.exp(-scaled))
    except OverflowError:
        return 0.0 if x < -6.0 else 1.0


def _sigmoid(x: float) -> float:
    """Standard sigmoid function: maps any real number to (0, 1)."""
    try:
        return 1.0 / (1.0 + math.exp(-x))
    except OverflowError:
        return 0.0 if x < 0 else 1.0

