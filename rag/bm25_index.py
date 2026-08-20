"""
rag/bm25_index.py

In-memory BM25 keyword index over the ChromaDB collection.

Used alongside semantic (vector) search to form hybrid retrieval.
BM25 excels at exact keyword matching — e.g. "75%", "CGPA", "Form No. 12",
"Section 4.2" — where dense embeddings often fail.

The index is built lazily on first use and rebuilt automatically when the
ChromaDB collection grows (stale detection by chunk count).
"""

import sys
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from rank_bm25 import BM25Okapi
    _BM25_AVAILABLE = True
except ImportError:
    _BM25_AVAILABLE = False


class BM25Index:
    """
    Thread-safe, lazily-built BM25 index over all chunks in ChromaDB.

    Usage:
        index = BM25Index()
        index.ensure_built(collection)          # call before each search
        results = index.search("attendance 75%", top_k=20)
    """

    def __init__(self):
        self._index = None
        self._entries: list[dict] = []   # parallel to BM25 corpus
        self._chunk_count: int = 0
        self._lock = Lock()

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def available(self) -> bool:
        return _BM25_AVAILABLE

    def ensure_built(self, collection) -> None:
        """Rebuild the index if the collection has grown since last build."""
        current_count = collection.count()
        with self._lock:
            if current_count == self._chunk_count and self._index is not None:
                return
            self._build(collection, current_count)

    def search(self, query: str, top_k: int) -> list[dict]:
        """
        Return the top_k most relevant chunks for `query` according to BM25.

        Each result dict has the same shape as retriever.retrieve() output,
        plus a  bm25_score  key.
        """
        if not _BM25_AVAILABLE or self._index is None or not self._entries:
            return []

        tokens = _tokenize(query)
        if not tokens:
            return []

        with self._lock:
            scores = self._index.get_scores(tokens)
            entries = list(self._entries)   # snapshot

        # Rank and filter
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        results = []
        for i in ranked[:top_k]:
            if scores[i] <= 0:
                break
            entry = dict(entries[i])
            entry["bm25_score"] = float(scores[i])
            results.append(entry)

        return results

    # ── Private ───────────────────────────────────────────────────────────────

    def _build(self, collection, count: int) -> None:
        """Must be called under self._lock."""
        if count == 0:
            self._index = None
            self._entries = []
            self._chunk_count = 0
            return

        # Fetch all chunks from ChromaDB (metadata + text)
        all_data = collection.get(include=["documents", "metadatas"])

        self._entries = []
        corpus: list[list[str]] = []

        for doc_text, meta in zip(all_data["documents"], all_data["metadatas"]):
            self._entries.append({
                "text":          doc_text,
                "score":         0.0,
                "doc_name":      meta.get("doc_name", "Unknown Document"),
                "category":      meta.get("category", "general"),
                "file_name":     meta.get("file_name", ""),
                "chunk_index":   meta.get("chunk_index", "0"),
                "academic_year": meta.get("academic_year", ""),
                "doc_hash":      meta.get("doc_hash", ""),
            })
            corpus.append(_tokenize(doc_text))

        self._index = BM25Okapi(corpus)
        self._chunk_count = count
        print(f"[BM25] Index built: {count} chunks.")


def _tokenize(text: str) -> list[str]:
    """Simple lowercase word tokenizer for BM25."""
    return text.lower().split()


# Global singleton
bm25_index = BM25Index()
