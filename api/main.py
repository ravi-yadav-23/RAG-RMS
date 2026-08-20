"""
api/main.py — FastAPI application entry point

Run with:
    uvicorn api.main:app --reload --host 127.0.0.1 --port 8000

Or use the convenience script:
    python run.py
"""

import asyncio
import sys
from pathlib import Path
from contextlib import asynccontextmanager

# Ensure project root is on the path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

import config
from api.routes.chat import router as chat_router
from api.routes.ingest import router as ingest_router
from api.models import HealthResponse
from api.session import session_store
from rag.retriever import get_db_stats


# ───────────────────────────────────────────────────────────────────────────────
# Startup / shutdown (lifespan replaces deprecated @app.on_event)
# ───────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: validate config, launch background tasks. Shutdown: cancel them."""
    try:
        config.validate_config()
        print("[CONFIG] Config validated — Gemini API key found.")
    except ValueError as e:
        print(f"[CONFIG] WARNING: {e}")
        print("         The API will start but /api/chat will fail until the key is set.")

    # Background session cleanup — runs every 30 minutes
    async def _session_cleanup_loop():
        while True:
            await asyncio.sleep(1800)   # 30 minutes
            n = session_store.cleanup_expired()
            if n:
                print(f"[SESSION] Cleaned up {n} expired session(s).")

    cleanup_task = asyncio.create_task(_session_cleanup_loop())
    yield
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass   # expected on shutdown


from slowapi.errors import RateLimitExceeded
from api.limiter import limiter, custom_rate_limit_exceeded_handler

# ─────────────────────────────────────────────────────────────────────────────
# App setup
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="University AI Student Support",
    description=(
        "Stage 1 RAG chatbot — answers student queries from official university documents. "
        "No RMS integration yet."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Register rate limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, custom_rate_limit_exceeded_handler)

# Restrict CORS to configured origins (set ALLOWED_ORIGINS in .env)
# Default allows only localhost — never use '*' in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-Admin-Key", "X-Student-Id"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

app.include_router(chat_router)
app.include_router(ingest_router)

# Serve the frontend UI at /
frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_ui():
        return FileResponse(str(frontend_dir / "index.html"))


# ─────────────────────────────────────────────────────────────────────────────
# Health check
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/health", response_model=HealthResponse, tags=["Health"])
async def health():
    """Check API health and DB status."""
    stats = get_db_stats()
    return HealthResponse(
        status="ok",
        db_chunk_count=stats["total_chunks"],
        db_categories=stats["categories"],
        db_doc_count=len(stats["documents"]),
    )
