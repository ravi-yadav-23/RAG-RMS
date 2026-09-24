"""
api/main.py — FastAPI application entry point

Run with:
    uvicorn api.main:app --reload --host 127.0.0.1 --port 8000

Or use the convenience script:
    python run.py
"""

import asyncio
import logging
import sys
from pathlib import Path
from contextlib import asynccontextmanager

# Configure structured logging for the application
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("api.main")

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
from api.routes.classify import router as classify_router  # Stage 2: RMS Pre-Filing Assistant
from api.routes.admin import router as admin_router         # Admin Portal
from api.routes.notices import router as notices_router     # Public Campus Notices
from api.models import HealthResponse
from api.session import session_store
from rag.retriever import get_db_stats
from rag.llm import verify_gemini_connection


# ───────────────────────────────────────────────────────────────────────────────
# Startup / shutdown (lifespan replaces deprecated @app.on_event)
# ───────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: validate config, verify LLM, launch background tasks. Shutdown: cancel them."""
    try:
        config.validate_config()
        logger.info("[CONFIG] Configuration validated successfully.")
    except ValueError as e:
        logger.warning("[CONFIG] Warning: %s", e)

    # Validate RMS Taxonomy
    try:
        from rag.classifier import get_full_taxonomy
        tax = get_full_taxonomy()
        cat_types = tax.get("category_types", [])
        if not cat_types:
            logger.error("[STARTUP] CRITICAL: RMS Taxonomy in data.json is EMPTY! Category routing will fail.")
        else:
            total_cats = sum(len(mc.get("categories", [])) for ct in cat_types for mc in ct.get("master_categories", []))
            logger.info("[STARTUP] RMS Taxonomy loaded: %d category types, %d categories mapped.", len(cat_types), total_cats)
    except Exception as exc:
        logger.error("[STARTUP] Error validating RMS taxonomy: %s", exc)

    # Verify Gemini connectivity
    if config.GEMINI_API_KEY and config.GEMINI_API_KEY != "your_gemini_api_key_here":
        try:
            verified = verify_gemini_connection()
            if verified:
                logger.info("[STARTUP] Gemini model connection established and verified.")
            else:
                logger.warning("[STARTUP] Gemini model verification test failed. Check API key.")
        except Exception as exc:
            logger.warning("[STARTUP] Error verifying Gemini connectivity: %s", exc)

    # Background auto-ingestion task — runs asynchronously so port binding is NOT delayed
    async def _auto_ingest_bg():
        await asyncio.sleep(2)  # Give uvicorn 2 seconds to bind port first
        try:
            stats = get_db_stats()
            if stats["total_chunks"] == 0:
                logger.info("[STARTUP] Vector store is empty (0 chunks). Running background auto-ingestion of documents/ folder...")
                docs_dir = Path(__file__).resolve().parent.parent / "documents"
                if docs_dir.exists():
                    from ingestion.embedder import ingest_folder
                    results = await asyncio.to_thread(ingest_folder, str(docs_dir))
                    new_stats = get_db_stats()
                    logger.info("[STARTUP] Auto-ingestion complete. Loaded %d chunks from %d files.", new_stats["total_chunks"], len(results))
        except Exception as exc:
            logger.warning("[STARTUP] Could not run auto-ingestion check: %s", exc)

    ingest_task = asyncio.create_task(_auto_ingest_bg())

    # Background session cleanup — runs every 30 minutes
    async def _session_cleanup_loop():
        while True:
            await asyncio.sleep(1800)   # 30 minutes
            n = session_store.cleanup_expired()
            if n:
                logger.info("[SESSION] Cleaned up %d expired session(s).", n)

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
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-Admin-Key", "X-Student-Id"],
)

# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

app.include_router(chat_router)
app.include_router(ingest_router)
app.include_router(classify_router)  # Stage 2: POST /api/rms/preflight + GET /api/rms/taxonomy
app.include_router(admin_router)     # Admin Portal: /api/admin/*
app.include_router(notices_router)   # Public Notices: /api/notices/*

# Serve the student-facing frontend UI at /
frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_ui():
        return FileResponse(str(frontend_dir / "index.html"))

# Serve the Admin Portal at /admin
admin_frontend_dir = Path(__file__).resolve().parent.parent / "frontend" / "admin"
if admin_frontend_dir.exists():
    app.mount("/admin-static", StaticFiles(directory=str(admin_frontend_dir)), name="admin-static")

    @app.api_route("/admin", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_admin_ui():
        return FileResponse(str(admin_frontend_dir / "index.html"))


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
