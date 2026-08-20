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

import sys
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from ingestion.embedder import get_collection, get_embed_model
from rag.bm25_index import bm25_index


# ─────────────────────────────────────────────────────────────────────────────
# Stats cache — avoids loading 1000+ chunks on every /api/health call
# ─────────────────────────────────────────────────────────────────────────────

class _StatsCache:
    def __init__(self):
        self._lock = Lock()
        self._cached_count: int = -1
        self._cached_stats: dict = {}

    def get(self, collection) -> dict:
        count = collection.count()
        with self._lock:
            if count == self._cached_count and self._cached_stats:
                return dict(self._cached_stats)

            if count == 0:
                stats = {"total_chunks": 0, "categories": [], "documents": []}
            else:
                sample = collection.get(
                    limit=min(count, 2000), include=["metadatas"]
                )
                categories = sorted({m.get("category", "general") for m in sample["metadatas"]})
                doc_names  = sorted({m.get("doc_name", "") for m in sample["metadatas"]})
                stats = {
                    "total_chunks": count,
                    "categories":   categories,
                    "documents":    doc_names,
                }

            self._cached_count = count
            self._cached_stats = dict(stats)
            return stats


_stats_cache = _StatsCache()


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def retrieve(
    query: str,
    top_k: int = None,
    category_filter: Optional[str] = None,
) -> list[dict]:
    """
    Hybrid retrieval: BM25 + semantic search merged with Reciprocal Rank Fusion.

    Args:
        query:           Student's question (pre-processed by query_processor).
        top_k:           Number of results. Defaults to config.TOP_K_RETRIEVAL.
        category_filter: Optional 'category' field filter (applied to semantic leg only).

    Returns:
        List of result dicts sorted by hybrid relevance (best first):
        [
            {
                "text":          str,
                "score":         float,   # cosine similarity from semantic leg
                "rrf_score":     float,   # RRF combined score (used for ranking)
                "doc_name":      str,
                "category":      str,
                "file_name":     str,
                "chunk_index":   str,
                "academic_year": str,
                "doc_hash":      str,
            },
            ...
        ]
    """
    if top_k is None:
        top_k = config.TOP_K_RETRIEVAL

    collection = get_collection()
    if collection.count() == 0:
        return []

    # ── Semantic leg ────────────────────────────────────────────────────────
    semantic_results = _semantic_search(query, top_k * 2, category_filter, collection)

    # ── BM25 leg ─────────────────────────────────────────────────────────────
    bm25_top_k = getattr(config, "BM25_TOP_K", 20)
    if bm25_index.available:
        bm25_index.ensure_built(collection)
        bm25_results = bm25_index.search(query, top_k=bm25_top_k)
        # Apply category filter manually if provided
        if category_filter:
            bm25_results = [r for r in bm25_results if r.get("category") == category_filter]
    else:
        bm25_results = []

    # ── RRF Merge ─────────────────────────────────────────────────────────────
    merged = _reciprocal_rank_fusion(semantic_results, bm25_results)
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
    semantic_results: list[dict],
    bm25_results: list[dict],
    k: int = 60,
) -> list[dict]:
    """
    Merge two ranked lists using Reciprocal Rank Fusion (RRF).

    RRF score for a document d:
        RRF(d) = Σ_r  1 / (k + rank_r(d))

    where rank_r is the 1-based rank in list r. Documents appearing in
    both lists get a higher combined score than those in only one.
    Documents not in a list are simply absent (not penalised from that list).

    k=60 is the standard value from the original RRF paper (Cormack 2009).
    """
    rrf_scores: dict[str, float] = {}
    chunk_data: dict[str, dict] = {}

    def _key(result: dict) -> str:
        return f"{result['doc_hash']}_{result['chunk_index']}"

    for rank, result in enumerate(semantic_results):
        key = _key(result)
        rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (k + rank + 1)
        chunk_data[key] = result

    for rank, result in enumerate(bm25_results):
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
