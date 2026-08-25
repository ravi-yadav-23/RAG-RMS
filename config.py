"""
config.py — Central configuration loaded from .env
All modules import settings from here.

Security-sensitive settings
  ADMIN_API_KEY   — Required. Protects the /api/ingest, /api/stats, and
                    /api/ingest reset endpoints. Generate with:
                        python -c "import secrets; print(secrets.token_hex(32))"
  ALLOWED_ORIGINS — Comma-separated list of allowed CORS origins.
                    Use '*' ONLY for local development.
"""

import os
from dotenv import load_dotenv

# ── Offline HuggingFace Cache ───────────────────────────────────────────────
# Both embedding and reranker models are already downloaded locally.
# Setting offline mode prevents slow network calls checking huggingface.co on boot.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

load_dotenv()

# ── LLM ────────────────────────────────────────────────────────────────────
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# ── Embeddings ──────────────────────────────────────────────────────────────
EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")

# ── ChromaDB ────────────────────────────────────────────────────────────────
CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", "./vector_store")
CHROMA_COLLECTION: str = os.getenv("CHROMA_COLLECTION", "university_docs")

# ── Chunking ────────────────────────────────────────────────────────────────
CHUNK_SIZE: int = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "100"))

# ── Retrieval ────────────────────────────────────────────────────────────────
TOP_K_RETRIEVAL: int = int(os.getenv("TOP_K_RETRIEVAL", "12"))
TOP_K_RERANK: int = int(os.getenv("TOP_K_RERANK", "5"))
CONFIDENCE_THRESHOLD: float = float(os.getenv("CONFIDENCE_THRESHOLD", "0.45"))
HIGH_CONFIDENCE_THRESHOLD: float = float(os.getenv("HIGH_CONFIDENCE_THRESHOLD", "0.75"))

# ── Hybrid search (BM25 + semantic) ──────────────────────────────────────────
# BM25_TOP_K: number of BM25 candidates before RRF merge (independent of TOP_K_RETRIEVAL)
BM25_TOP_K: int = int(os.getenv("BM25_TOP_K", "20"))

# ── Reranker thresholds (cross-encoder logit → sigmoid → 0-1) ────────────────
# Use sigmoid(raw_logit) to normalise. These defaults are calibrated for
# ms-marco-MiniLM-L-6-v2 on university-policy-style queries.
RERANK_HIGH_THRESHOLD: float = float(os.getenv("RERANK_HIGH_THRESHOLD", "0.72"))
RERANK_MEDIUM_THRESHOLD: float = float(os.getenv("RERANK_MEDIUM_THRESHOLD", "0.45"))
RERANK_GAP_THRESHOLD: float = float(os.getenv("RERANK_GAP_THRESHOLD", "0.10"))

# ── API ──────────────────────────────────────────────────────────────────────
API_HOST: str = os.getenv("API_HOST", "127.0.0.1")
API_PORT: int = int(os.getenv("API_PORT", "8000"))

# ── Security ─────────────────────────────────────────────────────────────────
# Admin API key — required to call /api/ingest and /api/stats.
# Generate: python -c "import secrets; print(secrets.token_hex(32))"
ADMIN_API_KEY: str = os.getenv("ADMIN_API_KEY", "")

# CORS allowed origins. Comma-separated. Never use '*' in production.
# Example: "http://localhost:3000,https://student.university.edu"
_raw_origins: str = os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000")
ALLOWED_ORIGINS: list[str] = [o.strip() for o in _raw_origins.split(",") if o.strip()]

# Safe document root — ingest API will refuse to read outside this path.
# Defaults to ./documents relative to the project root.
DOCUMENTS_ROOT: str = os.getenv("DOCUMENTS_ROOT", "")

# ── Rate Limiting (slowapi / limits format) ──────────────────────────────────
# Default: 60 questions per day per student/user
CHAT_RATE_LIMIT: str = os.getenv("CHAT_RATE_LIMIT", "60/day")
INGEST_RATE_LIMIT: str = os.getenv("INGEST_RATE_LIMIT", "10/hour")

# ── Session Memory (Number of turn pairs retained for context) ───────────────
SESSION_MEMORY_PAIRS: int = int(os.getenv("SESSION_MEMORY_PAIRS", "8"))


# ── Supported document categories ────────────────────────────────────────────
DOCUMENT_CATEGORIES = [
    "academic",
    "hostel",
    "fees",
    "examination",
    "scholarships",
    "general",
]

# ── Validation ───────────────────────────────────────────────────────────────
def validate_config() -> None:
    """Raise on startup if critical config is missing."""
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is not set. "
            "Copy .env.example to .env and add your key from "
            "https://aistudio.google.com/app/apikey"
        )

    if not ADMIN_API_KEY:
        # Not a hard crash — local dev can run without it — but shout loudly.
        import warnings
        warnings.warn(
            "ADMIN_API_KEY is not set. "
            "Admin endpoints (/api/ingest, /api/stats) will return 503. "
            "Generate a key: python -c \"import secrets; print(secrets.token_hex(32))\"",
            stacklevel=2,
        )
