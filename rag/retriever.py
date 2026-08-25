"""
rag/retriever.py

Retrieves the most relevant document chunks from ChromaDB for a student query.

Implements HYBRID SEARCH: BM25 keyword search + semantic vector search,
merged via Reciprocal Rank Fusion (RRF).

Why hybrid?
  - Semantic search: understands meaning, handles paraphrases and Hinglish
  - BM25:           exact keyword matching for "75%", "CGPA", "Section 4.2",
                    regulation numbers, form names, etc.
  - RRF merge:      both lists contribute without needing score normalisation

Config vars (from .env):
    HYBRID_ALPHA=0.5    # 0=pure BM25, 1=pure semantic, 0.5=balanced
    BM25_TOP_K=20       # BM25 candidates before RRF merge
    TOP_K_RETRIEVAL=8   # final hybrid results before reranking
"""

import logging
import sys
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from ingestion.embedder import get_collection, get_embed_model
from rag.bm25_index import bm25_index
from rag.query_processor import generate_step_back_query

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Stats cache — avoids loading 1000+ chunks on every /api/health call
# ─────────────────────────────────────────────────────────────────────────────

class _StatsCache:
    """Thread-safe TTL cache for collection stats."""

    def __init__(self, ttl: float = 30.0):
        self._ttl   = ttl
        self._time  = 0.0
        self._data  = {}
        self._count = -1
        self._lock  = Lock()

    def get(self, collection) -> dict:
        import time
        now = time.monotonic()
        with self._lock:
            current_count = collection.count()
            # Invalidate if count changed OR TTL expired
            if current_count != self._count or now - self._time > self._ttl:
                docs = collection.get(include=["metadatas"])
                metas = docs.get("metadatas", [])
                doc_names = list({m.get("doc_name", "") for m in metas if m.get("doc_name")})
                categories = list({m.get("category", "") for m in metas if m.get("category")})
                self._data = {
                    "total_chunks": current_count,
                    "documents":    doc_names,
                    "categories":   categories,
                }
                self._count = current_count
                self._time  = now
            return dict(self._data)

_stats_cache = _StatsCache()


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def retrieve(
    query: str,
    top_k: int = None,
    category_filter: Optional[str] = None,
    include_step_back: bool = True,
) -> list[dict]:
    """
    Hybrid Dual-Path retrieval: BM25 + semantic search merged with Multi-List RRF.

    Executes dual candidate retrieval:
      1. Primary Query: Direct semantic & keyword search
      2. Step-Back Query: Generalized conceptual intent (abstracting proper nouns & numbers)

    Merged via Reciprocal Rank Fusion (RRF) so governing policy sections are always captured.

    Args:
        query:             Student's question (pre-processed by query_processor).
        top_k:             Number of results. Defaults to config.TOP_K_RETRIEVAL.
        category_filter:   Optional 'category' field filter (applied to semantic leg only).
        include_step_back: Whether to execute the dual step-back retrieval leg.

    Returns:
        List of result dicts sorted by hybrid relevance (best first).
    """
    if top_k is None:
        top_k = config.TOP_K_RETRIEVAL

    collection = get_collection()
    if collection.count() == 0:
        return []

    ranked_lists: list[list[dict]] = []

    # ── 1. Primary Query Retrieval (Semantic + BM25) ──────────────────────────
    semantic_results = _semantic_search(query, top_k * 2, category_filter, collection)
    if semantic_results:
        ranked_lists.append(semantic_results)

    bm25_top_k = getattr(config, "BM25_TOP_K", 20)
    if bm25_index.available:
        bm25_index.ensure_built(collection)
        bm25_results = bm25_index.search(query, top_k=bm25_top_k)
        if category_filter:
            bm25_results = [r for r in bm25_results if r.get("category") == category_filter]
        if bm25_results:
            ranked_lists.append(bm25_results)

    # ── 2. Step-Back Intent Retrieval (Dual-Path) ─────────────────────────────
    if include_step_back:
        step_back_query = generate_step_back_query(query)
        if step_back_query and step_back_query.strip() != query.strip():
            sb_semantic = _semantic_search(step_back_query, top_k * 2, category_filter, collection)
            if sb_semantic:
                ranked_lists.append(sb_semantic)

            if bm25_index.available:
                sb_bm25 = bm25_index.search(step_back_query, top_k=bm25_top_k)
                if category_filter:
                    sb_bm25 = [r for r in sb_bm25 if r.get("category") == category_filter]
                if sb_bm25:
                    ranked_lists.append(sb_bm25)

    # ── 3. Multi-List RRF Merge ───────────────────────────────────────────────
    merged = _reciprocal_rank_fusion(ranked_lists)
    return merged[:top_k]


def get_db_stats() -> dict:
    """Return basic stats about the current vector DB (cached by chunk count)."""
    return _stats_cache.get(get_collection())


# ─────────────────────────────────────────────────────────────────────────────
# Private helpers
# ─────────────────────────────────────────────────────────────────────────────

def _semantic_search(
    query: str,
    top_k: int,
    category_filter: Optional[str],
    collection,
) -> list[dict]:
    """Run dense vector search against ChromaDB."""
    model = get_embed_model()
    query_embedding = model.encode([query], show_progress_bar=False)[0].tolist()

    where = {"category": category_filter} if category_filter else None

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, collection.count()),
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    chunks = []
    for doc, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        similarity = max(0.0, 1.0 - dist)   # cosine: dist = 1 - similarity
        chunks.append({
            "text":          doc,
            "score":         round(similarity, 4),
            "rrf_score":     0.0,
            "doc_name":      meta.get("doc_name", "Unknown Document"),
            "category":      meta.get("category", "general"),
            "file_name":     meta.get("file_name", ""),
            "chunk_index":   meta.get("chunk_index", "0"),
            "academic_year": meta.get("academic_year", ""),
            "doc_hash":      meta.get("doc_hash", ""),
        })

    return chunks


def _reciprocal_rank_fusion(
    ranked_lists: list[list[dict]],
    k: int = 60,
) -> list[dict]:
    """
    Merge multiple ranked lists using Reciprocal Rank Fusion (RRF).

    RRF score for a document d:
        RRF(d) = Σ_r  1 / (k + rank_r(d))

    where rank_r is the 1-based rank in list r. Documents appearing across
    multiple lists (e.g. semantic + BM25 + step-back) get higher combined scores.
    k=60 is the standard value from the original RRF paper (Cormack 2009).
    """
    if not ranked_lists:
        return []

    rrf_scores: dict[str, float] = {}
    chunk_data: dict[str, dict] = {}

    def _key(result: dict) -> str:
        return f"{result['doc_hash']}_{result['chunk_index']}"

    for r_list in ranked_lists:
        for rank, result in enumerate(r_list):
            key = _key(result)
            rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (k + rank + 1)
            if key not in chunk_data:
                chunk_data[key] = result

    sorted_keys = sorted(rrf_scores, key=lambda x: rrf_scores[x], reverse=True)
    merged = []
    for key in sorted_keys:
        entry = dict(chunk_data[key])
        entry["rrf_score"] = round(rrf_scores[key], 6)
        merged.append(entry)

    return merged

