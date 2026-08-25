import logging
import re
import sys
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

logger = logging.getLogger(__name__)

try:
    from rank_bm25 import BM25Okapi
    _BM25_AVAILABLE = True
except ImportError:
    _BM25_AVAILABLE = False


# Common English stopwords to ignore in BM25 keyword matching
_STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "did", "do", "does", "doing", "don't", "down", "during", "each", "few", "for",
    "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers",
    "herself", "him", "himself", "his", "how", "i", "if", "in", "into", "is",
    "isn't", "it", "its", "itself", "just", "me", "more", "most", "my", "myself",
    "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other", "ought",
    "our", "ours", "ourselves", "out", "over", "own", "same", "she", "should",
    "so", "some", "such", "than", "that", "the", "their", "theirs", "them",
    "themselves", "then", "there", "these", "they", "this", "those", "through",
    "to", "too", "under", "until", "up", "very", "was", "we", "were", "what",
    "when", "where", "which", "while", "who", "whom", "why", "with", "would",
    "you", "your", "yours", "yourself", "yourselves"
}

_TOKEN_PATTERN = re.compile(r"\b\d+%\b|\b\d+\.\d+\b|\b[a-zA-Z0-9_]+\b")


def _stem_word(word: str) -> str:
    """Lightweight morphological stemmer for English policy terms."""
    if len(word) <= 3 or word.endswith("%"):
        return word
    for suffix in ("ations", "ation", "ments", "ment", "ances", "ance", "ences", "ence",
                   "esses", "ities", "ingly", "able", "ible", "ying", "ting", "ning",
                   "ing", "ies", "ers", "ted", "ded", "sed", "ved", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[:-len(suffix)]
    return word


def _tokenize(text: str) -> list[str]:
    """
    Robust tokenizer for BM25:
    - Preserves exact numeric percentages (e.g. '75%', '100%') and section numbers ('4.2')
    - Strips noisy punctuation and lowercases
    - Filters common stopwords
    - Applies morphological suffix stemming (e.g. 'attendance' / 'attending' -> 'attend')
    """
    if not text:
        return []
    raw_tokens = _TOKEN_PATTERN.findall(text.lower())
    clean_tokens = []
    for token in raw_tokens:
        if token not in _STOPWORDS and len(token) > 1:
            clean_tokens.append(_stem_word(token))
    return clean_tokens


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
        logger.info("[BM25] Index built with stemmed tokens: %d chunks.", count)


# Global singleton
bm25_index = BM25Index()

