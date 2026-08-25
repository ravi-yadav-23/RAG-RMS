"""
api/routes/ingest.py — Document ingestion endpoint (admin use only)

ALL routes here require the  X-Admin-Key  HTTP header.
See api/auth.py for the authentication implementation.
"""

import sys
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import config
from api.auth import require_admin_key
from api.models import IngestRequest, IngestResponse, StatsResponse
from api.limiter import limiter
from ingestion.embedder import ingest_folder, ingest_file, reset_collection, get_collection
from rag.retriever import get_db_stats

router = APIRouter(prefix="/api", tags=["Ingestion"])

# ─────────────────────────────────────────────────────────────────────────────
# Safe document root — ALL ingestion paths must resolve inside this directory.
# ─────────────────────────────────────────────────────────────────────────────

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

def _get_documents_root() -> Path:
    """
    Return the canonical documents root directory.

    Reads from config.DOCUMENTS_ROOT (env var) if set; otherwise defaults
    to  <project_root>/documents/. Always returns an absolute, resolved path.
    """
    if config.DOCUMENTS_ROOT:
        root = Path(config.DOCUMENTS_ROOT).resolve()
    else:
        root = (_PROJECT_ROOT / "documents").resolve()
    return root


def _safe_resolve(raw_path: str, must_exist: bool = True) -> Path:
    """
    Resolve a user-supplied path and verify it is inside DOCUMENTS_ROOT.

    Raises HTTPException 400 if the path escapes the allowed directory.
    Raises HTTPException 404 if must_exist=True and the path does not exist.

    This prevents path traversal attacks like  ../../etc/passwd  or
    absolute paths pointing outside the documents directory.
    """
    docs_root = _get_documents_root()

    # Resolve relative to documents root if not already absolute
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = docs_root / candidate

    try:
        resolved = candidate.resolve()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid path.")

    # The critical check: resolved path must be inside (or equal to) docs_root
    try:
        resolved.relative_to(docs_root)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Access denied: path is outside the permitted documents directory "
                f"({docs_root}). Only paths inside the documents folder are allowed."
            ),
        )

    if must_exist and not resolved.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Path not found: {resolved}",
        )

    return resolved


# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/ingest", response_model=IngestResponse)
@limiter.limit(config.INGEST_RATE_LIMIT)
async def ingest(
    request: Request,
    body: IngestRequest,
    _: None = Depends(require_admin_key),  # ← admin only
):
    """
    Trigger document ingestion.

    Provide either `folder` or `file` (relative to the documents directory,
    or an absolute path that still resolves inside the documents directory).
    Set `reset=true` to clear the vector DB first.

    **Requires** `X-Admin-Key` header.

    > ⚠️ This is a synchronous call — for large folders it may take time.
    """
    # ── 1. Resolve and validate paths FIRST (before any destructive action) ──
    if body.folder:
        folder_path = _safe_resolve(body.folder, must_exist=True)
        if not folder_path.is_dir():
            raise HTTPException(status_code=400, detail=f"Not a directory: {folder_path}")

    elif body.file:
        file_path = _safe_resolve(body.file, must_exist=True)
        if not file_path.is_file():
            raise HTTPException(status_code=400, detail=f"Not a file: {file_path}")

    else:
        # Default: ingest everything in the documents root
        folder_path = _safe_resolve(".", must_exist=True)

    # ── 2. Reset ONLY after validation succeeds ───────────────────────────────
    if body.reset:
        reset_collection()

    # ── 3. Ingest ─────────────────────────────────────────────────────────────
    if body.file:
        results = [ingest_file(str(file_path))]
    else:
        results = ingest_folder(str(folder_path))

    ingested = [r for r in results if r["status"] == "ingested"]
    skipped  = [r for r in results if r["status"] == "skipped"]
    errored  = [r for r in results if r["status"] == "error"]

    return IngestResponse(
        status="completed",
        files_ingested=len(ingested),
        files_skipped=len(skipped),
        files_errored=len(errored),
        total_chunks=get_collection().count(),
        details=results,
    )


@router.delete("/ingest/document/{file_name}")
async def delete_document(
    file_name: str,
    _: None = Depends(require_admin_key),  # ← admin only
):
    """
    Delete all chunks associated with a specific file from ChromaDB.
    Allows updating/removing single documents without wiping the whole database.
    """
    collection = get_collection()
    existing = collection.get(where={"file_name": file_name})
    if not existing or not existing.get("ids"):
        raise HTTPException(status_code=404, detail=f"No chunks found for document: {file_name}")

    count = len(existing["ids"])
    collection.delete(where={"file_name": file_name})

    return {
        "status": "deleted",
        "file_name": file_name,
        "chunks_deleted": count,
    }


@router.get("/stats", response_model=StatsResponse)
async def stats(
    _: None = Depends(require_admin_key),  # ← admin only
):
    """
    Return vector DB statistics.
    **Requires** `X-Admin-Key` header.
    """
    db_stats = get_db_stats()
    return StatsResponse(
        total_chunks=db_stats["total_chunks"],
        categories=db_stats["categories"],
        documents=db_stats["documents"],
    )


@router.get("/admin/analytics")
async def get_analytics(
    limit: int = 1000,
    _: None = Depends(require_admin_key),  # ← admin only
):
    """
    Return query analytics, knowledge gaps, escalation rates, and most-cited docs.
    **Requires** `X-Admin-Key` header.
    """
    from api.analytics import get_analytics_summary
    return get_analytics_summary(limit=limit)

