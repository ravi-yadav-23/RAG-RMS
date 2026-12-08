"""
api/routes/admin.py — Admin Portal REST API

All routes require X-Admin-Key header (same key as ingest/stats endpoints).
See api/auth.py for implementation.

Endpoints:
    GET  /api/admin/ping                          → Auth check
    GET  /api/admin/documents                     → List docs by category
    POST /api/admin/documents/upload              → Upload + ingest a document
    PUT  /api/admin/documents/{filename}/replace  → Replace + re-ingest a document
    DELETE /api/admin/documents/{filename}        → Delete file + vector chunks
    GET  /api/admin/faqs                          → List FAQ entries by category
    POST /api/admin/faqs                          → Add new FAQ entry
    DELETE /api/admin/faqs/{faq_id}               → Delete a specific FAQ entry
    GET  /api/admin/analytics                     → Full analytics dashboard data
"""

import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Header, Request
from fastapi.responses import FileResponse

import config
from api.auth import require_admin_key, create_admin_token
from api.limiter import limiter
from api.models import (
    AdminPingResponse,
    DocumentListItem,
    DocumentMoveRequest,
    DocumentRenameRequest,
    FAQCreateRequest,
    FAQUpdateRequest,
    FAQBatchImportRequest,
    CategoryCreateRequest,
    CategoryRenameRequest,
    NoticeCreateRequest,
    NoticeUpdateRequest,
    NoticeTestMatchRequest,
    AiTestQueryRequest,
)
from api.notices import (
    get_notices,
    get_notice,
    create_notice,
    update_notice,
    delete_notice,
    toggle_notice,
    get_notices_stats,
    get_live_notices,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["Admin Portal"])

_PROJECT_ROOT   = Path(__file__).resolve().parents[2]
_DOCUMENTS_ROOT = _PROJECT_ROOT / "documents"
_LOGS_DIR       = _PROJECT_ROOT / "logs"
_AUDIT_FILE     = _LOGS_DIR / "admin_audit.jsonl"

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".html", ".htm", ".txt"}
FAQ_SEPARATOR = "---FAQ_ENTRY---"


def _log_audit(action: str, **kwargs) -> None:
    try:
        _LOGS_DIR.mkdir(parents=True, exist_ok=True)
        entry = {"timestamp": datetime.now(timezone.utc).isoformat(), "action": action, **kwargs}
        with open(_AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as exc:
        logger.warning("[ADMIN AUDIT] Could not write audit entry: %s", exc)


def _get_categories() -> list[str]:
    if not _DOCUMENTS_ROOT.exists():
        return []
    return sorted([d.name for d in _DOCUMENTS_ROOT.iterdir() if d.is_dir()])


def _find_file(filename: str) -> Optional[Path]:
    for match in _DOCUMENTS_ROOT.rglob(filename):
        if match.is_file():
            return match
    return None


def _get_vector_db_info() -> dict:
    try:
        from ingestion.embedder import get_collection
        collection = get_collection()
        results = collection.get(include=["metadatas"])
        counts: dict[str, int] = {}
        for meta in (results.get("metadatas") or []):
            fname = meta.get("file_name", "")
            if fname:
                counts[fname] = counts.get(fname, 0) + 1
        return counts
    except Exception as exc:
        logger.warning("[ADMIN] Could not query ChromaDB: %s", exc)
        return {}


def _delete_from_vectordb(filename: str) -> int:
    try:
        from ingestion.embedder import get_collection
        collection = get_collection()
        existing = collection.get(where={"file_name": filename})
        ids = list(existing.get("ids") or [])
        # Also check lowercased filename if different to prevent case mismatch orphans
        if filename.lower() != filename:
            existing_lower = collection.get(where={"file_name": filename.lower()})
            for eid in (existing_lower.get("ids") or []):
                if eid not in ids:
                    ids.append(eid)
        if ids:
            collection.delete(ids=ids)
            logger.info("[ADMIN] Deleted %d chunks for '%s' from ChromaDB", len(ids), filename)
        return len(ids)
    except Exception as exc:
        logger.warning("[ADMIN] Could not delete '%s' from ChromaDB: %s", filename, exc)
        return 0


def _ingest_file_sync(file_path: str) -> dict:
    from ingestion.embedder import ingest_file
    return ingest_file(file_path)


def _validate_category(category: str) -> Path:
    raw = category.strip()
    safe = raw.lower().replace(" ", "_")
    if not all(c.isalnum() or c in ("_", "-") for c in safe):
        raise HTTPException(status_code=400, detail=f"Invalid category name: '{category}'")

    # Check if an existing category directory matches (case-insensitive)
    if _DOCUMENTS_ROOT.exists():
        for d in _DOCUMENTS_ROOT.iterdir():
            if d.is_dir() and (d.name.lower() == safe or d.name.lower() == raw.lower()):
                return d.resolve()

    folder = (_DOCUMENTS_ROOT / safe).resolve()
    try:
        folder.relative_to(_DOCUMENTS_ROOT.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Category path escapes documents root.")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _faq_file_path(category: str) -> Path:
    folder = _validate_category(category)
    # Check if an existing faq file exists in this directory (case-insensitive)
    for f in folder.glob("faq_*.txt"):
        return f
    # Otherwise standard name matching folder
    return folder / f"faq_{folder.name.lower().replace(' ', '_')}.txt"


def _read_faq_entries(category: str) -> list[dict]:
    faq_path = _faq_file_path(category)
    if not faq_path.exists():
        return []
    entries = []
    try:
        content = faq_path.read_text(encoding="utf-8")
        blocks = content.strip().split(FAQ_SEPARATOR)
        for block in blocks:
            block = block.strip()
            if not block:
                continue
            entry = {}
            lines = block.splitlines()
            answer_lines = []
            in_answer = False
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("FAQ_ID:"):
                    entry["faq_id"] = stripped[len("FAQ_ID:"):].strip()
                elif stripped.startswith("CATEGORY:"):
                    entry["category"] = stripped[len("CATEGORY:"):].strip()
                elif stripped.startswith("CREATED_AT:"):
                    entry["created_at"] = stripped[len("CREATED_AT:"):].strip()
                elif stripped.startswith("Q:"):
                    entry["question"] = stripped[2:].strip()
                    in_answer = False
                elif stripped.startswith("A:"):
                    answer_lines = [stripped[2:].strip()]
                    in_answer = True
                elif in_answer and stripped:
                    answer_lines.append(stripped)
            if answer_lines:
                entry["answer"] = " ".join(answer_lines).strip()
            if entry.get("faq_id") and entry.get("question"):
                entry.setdefault("category", category)
                entry.setdefault("created_at", "")
                entries.append(entry)
    except Exception as exc:
        logger.warning("[ADMIN FAQ] Could not read FAQ file for '%s': %s", category, exc)
    return entries


def _write_faq_entries(category: str, entries: list[dict]) -> None:
    faq_path = _faq_file_path(category)
    faq_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for entry in entries:
        lines.append(FAQ_SEPARATOR)
        lines.append(f"FAQ_ID: {entry['faq_id']}")
        lines.append(f"CATEGORY: {entry.get('category', category)}")
        lines.append(f"CREATED_AT: {entry.get('created_at', '')}")
        lines.append(f"Q: {entry['question']}")
        lines.append(f"A: {entry['answer']}")
        lines.append("")
    faq_path.write_text("\n".join(lines).strip(), encoding="utf-8")


async def _reingest_faq_file(category: str) -> int:
    faq_path = _faq_file_path(category)
    _delete_from_vectordb(faq_path.name)
    if faq_path.exists() and faq_path.stat().st_size > 50:
        result = await asyncio.to_thread(_ingest_file_sync, str(faq_path))
        return result.get("chunks", 0)
    return 0


@router.get("/ping", response_model=AdminPingResponse)
@limiter.limit("10/minute")
async def admin_ping(request: Request, _: None = Depends(require_admin_key)):
    """Auth check & JWT issuance — rate-limited to 10 requests/minute."""
    token = create_admin_token(expires_in=14400)
    return AdminPingResponse(
        status="ok",
        message="Admin credentials verified. Welcome to the LPU Knowledge Base Admin Portal.",
        token=token,
        expires_in=14400,
    )


@router.get("/documents")
async def list_documents(
    category: Optional[str] = Query(None),
    _: None = Depends(require_admin_key),
):
    """List all documents by category with chunk counts from ChromaDB."""
    if not _DOCUMENTS_ROOT.exists():
        return {"categories": [], "documents": [], "total": 0}

    vector_counts = _get_vector_db_info()
    categories_to_scan = []
    if category:
        cat_path = _DOCUMENTS_ROOT / category.strip()
        if not cat_path.is_dir():
            raise HTTPException(status_code=404, detail=f"Category folder '{category}' not found.")
        categories_to_scan = [cat_path]
    else:
        categories_to_scan = [d for d in sorted(_DOCUMENTS_ROOT.iterdir()) if d.is_dir()]

    all_docs = []
    for cat_dir in categories_to_scan:
        for f in sorted(cat_dir.iterdir()):
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS:
                stat = f.stat()
                fname = f.name
                chunk_count = vector_counts.get(fname, 0)
                all_docs.append({
                    "filename":      fname,
                    "category":      cat_dir.name,
                    "size_bytes":    stat.st_size,
                    "last_modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
                    "in_vector_db":  chunk_count > 0,
                    "chunk_count":   chunk_count,
                })

    return {"categories": _get_categories(), "documents": all_docs, "total": len(all_docs)}


@router.get("/documents/{filename}/view")
async def view_document(
    filename: str,
    key: Optional[str] = Query(None),
    x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key"),
):
    """
    Serve a document file for inline viewing in a browser tab.
    Accepts X-Admin-Key header OR ?key= query parameter (for opening in a new browser tab).
    """
    provided_key = x_admin_key or key
    if not provided_key or not secrets.compare_digest(provided_key.encode(), config.ADMIN_API_KEY.encode()):
        raise HTTPException(status_code=403, detail="Invalid admin key.")

    file_path = _find_file(filename)
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found.")

    mime_type, _ = mimetypes.guess_type(str(file_path))
    if not mime_type:
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            mime_type = "application/pdf"
        elif ext in (".txt", ".log"):
            mime_type = "text/plain; charset=utf-8"
        elif ext in (".html", ".htm"):
            mime_type = "text/html"
        else:
            mime_type = "application/octet-stream"

    return FileResponse(
        path=str(file_path),
        media_type=mime_type,
        headers={"Content-Disposition": f'inline; filename="{file_path.name}"'}
    )


@router.post("/documents/upload")
async def upload_document(
    file:     UploadFile = File(...),
    category: str        = Form(...),
    _: None = Depends(require_admin_key),
):
    """Upload a new document and auto-ingest into ChromaDB."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{suffix}'.")

    cat_folder = _validate_category(category)
    dest_path  = cat_folder / file.filename
    contents   = await file.read()

    # SHA-256 Content-based deduplication check across knowledge base
    upload_hash = hashlib.sha256(contents).hexdigest()
    if _DOCUMENTS_ROOT.exists():
        for cat_dir in _DOCUMENTS_ROOT.iterdir():
            if cat_dir.is_dir():
                for existing in cat_dir.iterdir():
                    if existing.is_file() and existing.suffix.lower() in SUPPORTED_EXTENSIONS:
                        if existing.stat().st_size == len(contents):
                            try:
                                existing_hash = hashlib.sha256(existing.read_bytes()).hexdigest()
                                if existing_hash == upload_hash:
                                    raise HTTPException(
                                        status_code=409,
                                        detail=(
                                            f"Duplicate document detected! Exactly identical content already exists "
                                            f"as '{existing.name}' in category '{existing.parent.name}'. "
                                            f"Upload blocked to preserve vector search accuracy."
                                        ),
                                    )
                            except HTTPException:
                                raise
                            except Exception:
                                pass

    try:
        dest_path.write_bytes(contents)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {exc}")

    try:
        result = await asyncio.to_thread(_ingest_file_sync, str(dest_path))
    except Exception as exc:
        result = {"status": "error", "chunks": 0, "reason": str(exc)}

    chunks_added = result.get("chunks", 0)
    _log_audit("upload", filename=file.filename, category=category, chunks_added=chunks_added)

    return {
        "status":       result.get("status", "ingested"),
        "filename":     file.filename,
        "category":     category,
        "size_bytes":   len(contents),
        "chunks_added": chunks_added,
        "reason":       result.get("reason"),
    }


@router.put("/documents/{filename}/replace")
async def replace_document(
    filename: str,
    file:     UploadFile = File(...),
    _: None = Depends(require_admin_key),
):
    """Replace an existing document: delete old file + chunks, save + ingest new file."""
    old_path = _find_file(filename)
    if old_path is None:
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found.")

    category    = old_path.parent.name
    new_filename = file.filename or filename
    suffix = Path(new_filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{suffix}'.")

    try:
        old_path.unlink()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not delete old file: {exc}")

    chunks_removed = _delete_from_vectordb(filename)
    dest_path = old_path.parent / new_filename
    contents  = await file.read()

    try:
        dest_path.write_bytes(contents)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save new file: {exc}")

    try:
        result = await asyncio.to_thread(_ingest_file_sync, str(dest_path))
    except Exception as exc:
        result = {"status": "error", "chunks": 0, "reason": str(exc)}

    chunks_added = result.get("chunks", 0)
    _log_audit("replace", old_filename=filename, new_filename=new_filename, category=category,
               chunks_removed=chunks_removed, chunks_added=chunks_added)

    return {
        "status":         result.get("status", "replaced"),
        "old_filename":   filename,
        "new_filename":   new_filename,
        "category":       category,
        "chunks_removed": chunks_removed,
        "chunks_added":   chunks_added,
    }


@router.post("/documents/{filename}/reingest")
async def reingest_document(
    filename: str,
    _: None = Depends(require_admin_key),
):
    """Re-ingest a document file already on disk into ChromaDB vector database."""
    file_path = _find_file(filename)
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found on disk.")

    category = file_path.parent.name
    chunks_removed = _delete_from_vectordb(filename)

    try:
        result = await asyncio.to_thread(_ingest_file_sync, str(file_path))
    except Exception as exc:
        result = {"status": "error", "chunks": 0, "reason": str(exc)}

    chunks_added = result.get("chunks", 0)
    _log_audit("reingest", filename=filename, category=category,
               chunks_removed=chunks_removed, chunks_added=chunks_added)

    return {
        "status":         result.get("status", "ingested"),
        "filename":       filename,
        "category":       category,
        "chunks_removed": chunks_removed,
        "chunks_added":   chunks_added,
        "reason":         result.get("reason"),
    }


@router.post("/documents/reindex-all")
async def reindex_all_documents(_: None = Depends(require_admin_key)):
    """Re-ingest all supported documents in documents/ into ChromaDB."""
    if not _DOCUMENTS_ROOT.exists():
        raise HTTPException(status_code=404, detail="Documents directory not found.")

    files_to_ingest = []
    for cat_dir in sorted(_DOCUMENTS_ROOT.iterdir()):
        if cat_dir.is_dir():
            for f in sorted(cat_dir.iterdir()):
                if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS:
                    files_to_ingest.append(f)

    total_chunks = 0
    errors = []
    ingested_files = []

    for f in files_to_ingest:
        try:
            _delete_from_vectordb(f.name)
            res = await asyncio.to_thread(_ingest_file_sync, str(f))
            chunks = res.get("chunks", 0)
            total_chunks += chunks
            ingested_files.append({"file": f.name, "category": f.parent.name, "chunks": chunks})
        except Exception as exc:
            errors.append({"file": f.name, "error": str(exc)})

    _log_audit("reindex_all", total_files=len(files_to_ingest), total_chunks=total_chunks)
    return {
        "status": "completed",
        "total_files": len(files_to_ingest),
        "total_chunks": total_chunks,
        "files": ingested_files,
        "errors": errors,
    }


def _safe_resolve(path_str: str, must_exist: bool = False, is_file: Optional[bool] = None) -> Path:
    """Safely resolve a path relative to _DOCUMENTS_ROOT and ensure no directory traversal."""
    cleaned = path_str.strip().strip("/\\")
    target = (_DOCUMENTS_ROOT / cleaned).resolve()
    try:
        target.relative_to(_DOCUMENTS_ROOT.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Path escapes documents root.")
    if must_exist and not target.exists():
        raise HTTPException(status_code=404, detail=f"Path '{path_str}' not found.")
    if is_file is True and target.exists() and not target.is_file():
        raise HTTPException(status_code=400, detail=f"Path '{path_str}' is not a file.")
    if is_file is False and target.exists() and not target.is_dir():
        raise HTTPException(status_code=400, detail=f"Path '{path_str}' is not a directory.")
    return target


@router.post("/documents/move")
async def move_document(
    body: DocumentMoveRequest,
    _: None = Depends(require_admin_key),
):
    """Move a document file to another folder and re-ingest with updated category."""
    raw_source = body.source_path.strip()
    raw_target = body.target_folder.strip()

    source_file = None
    try:
        candidate = _safe_resolve(raw_source, must_exist=True, is_file=True)
        source_file = candidate
    except HTTPException:
        source_file = _find_file(Path(raw_source).name)

    if source_file is None or not source_file.is_file():
        raise HTTPException(status_code=404, detail=f"Source document '{raw_source}' not found.")

    if not raw_target:
        target_dir = _DOCUMENTS_ROOT
    else:
        target_dir = _safe_resolve(raw_target, must_exist=True, is_file=False)

    dest_file = target_dir / source_file.name

    if source_file.resolve() == dest_file.resolve():
        return {
            "status": "noop",
            "message": f"Document '{source_file.name}' is already in destination folder.",
            "filename": source_file.name,
            "category": target_dir.name if target_dir != _DOCUMENTS_ROOT else "general",
        }

    if dest_file.exists():
        raise HTTPException(
            status_code=409,
            detail=f"A document named '{source_file.name}' already exists in folder '{target_dir.name}'."
        )

    old_category = source_file.parent.name
    new_category = target_dir.name if target_dir != _DOCUMENTS_ROOT else "general"

    # Remove old vector chunks
    chunks_removed = _delete_from_vectordb(source_file.name)

    # Move file on disk
    try:
        shutil.move(str(source_file), str(dest_file))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to move file: {exc}")

    # Re-ingest at new location
    chunks_added = 0
    if dest_file.suffix.lower() in SUPPORTED_EXTENSIONS:
        try:
            res = await asyncio.to_thread(_ingest_file_sync, str(dest_file))
            chunks_added = res.get("chunks", 0)
        except Exception as exc:
            logger.warning("[ADMIN] Re-ingestion after move failed: %s", exc)

    _log_audit("document_move", filename=dest_file.name, old_category=old_category,
               new_category=new_category, chunks_updated=chunks_added)

    return {
        "status": "moved",
        "filename": dest_file.name,
        "old_category": old_category,
        "new_category": new_category,
        "chunks_removed": chunks_removed,
        "chunks_added": chunks_added,
    }


@router.post("/documents/rename")
async def rename_document(
    body: DocumentRenameRequest,
    _: None = Depends(require_admin_key),
):
    """Rename a document on disk and update its vector database entries."""
    raw_source = body.source_path.strip()
    raw_new_name = body.new_filename.strip()

    if "/" in raw_new_name or "\\" in raw_new_name or ".." in raw_new_name:
        raise HTTPException(status_code=400, detail="New filename must not contain directory separators or '..'.")

    source_file = None
    try:
        candidate = _safe_resolve(raw_source, must_exist=True, is_file=True)
        source_file = candidate
    except HTTPException:
        source_file = _find_file(Path(raw_source).name)

    if source_file is None or not source_file.is_file():
        raise HTTPException(status_code=404, detail=f"Source document '{raw_source}' not found.")

    new_suffix = Path(raw_new_name).suffix.lower()
    if new_suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{new_suffix}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    dest_file = source_file.parent / raw_new_name

    if dest_file.resolve() == source_file.resolve():
        return {"status": "noop", "filename": raw_new_name}

    if dest_file.exists():
        raise HTTPException(
            status_code=409,
            detail=f"A document named '{raw_new_name}' already exists in category '{source_file.parent.name}'."
        )

    old_name = source_file.name
    category = source_file.parent.name

    # Remove old vector chunks
    chunks_removed = _delete_from_vectordb(old_name)

    # Rename file on disk
    try:
        source_file.rename(dest_file)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to rename file: {exc}")

    # Re-ingest with new name
    chunks_added = 0
    try:
        res = await asyncio.to_thread(_ingest_file_sync, str(dest_file))
        chunks_added = res.get("chunks", 0)
    except Exception as exc:
        logger.warning("[ADMIN] Re-ingestion after rename failed: %s", exc)

    _log_audit("document_rename", old_filename=old_name, new_filename=raw_new_name,
               category=category, chunks_updated=chunks_added)

    return {
        "status": "renamed",
        "old_filename": old_name,
        "new_filename": raw_new_name,
        "category": category,
        "chunks_removed": chunks_removed,
        "chunks_added": chunks_added,
    }


# ── Category Management ──────────────────────────────────────────────────────

def _build_tree_node(path: Path, vector_counts: dict, rel_root: Path) -> dict:
    """Recursively build a tree node for a folder or file."""
    if path.is_dir():
        children = []
        for child in sorted(path.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
            children.append(_build_tree_node(child, vector_counts, rel_root))
        total_chunks = sum(
            vector_counts.get(f.name, 0)
            for f in path.rglob("*")
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
        )
        file_count = sum(
            1 for f in path.rglob("*")
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
        )
        return {
            "type": "folder",
            "name": path.name,
            "path": str(path.relative_to(rel_root)),
            "children": children,
            "file_count": file_count,
            "total_chunks": total_chunks,
        }
    else:
        stat = path.stat()
        chunk_count = vector_counts.get(path.name, 0)
        return {
            "type": "file",
            "name": path.name,
            "path": str(path.relative_to(rel_root)),
            "size_bytes": stat.st_size,
            "last_modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
            "in_vector_db": chunk_count > 0,
            "chunk_count": chunk_count,
            "supported": path.suffix.lower() in SUPPORTED_EXTENSIONS,
        }


@router.get("/filetree")
async def get_file_tree(_: None = Depends(require_admin_key)):
    """Return a full nested tree of all folders and files inside documents/ for the VS Code-style explorer."""
    if not _DOCUMENTS_ROOT.exists():
        return {"tree": [], "total_files": 0, "total_chunks": 0}

    vector_counts = _get_vector_db_info()
    tree = []
    total_files = 0
    total_chunks = 0

    for item in sorted(_DOCUMENTS_ROOT.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
        node = _build_tree_node(item, vector_counts, _DOCUMENTS_ROOT)
        tree.append(node)
        if node["type"] == "folder":
            total_files += node["file_count"]
            total_chunks += node["total_chunks"]
        else:
            total_files += 1
            total_chunks += node.get("chunk_count", 0)

    return {"tree": tree, "total_files": total_files, "total_chunks": total_chunks}


@router.post("/folders")
async def create_folder(
    body: dict,
    _: None = Depends(require_admin_key),
):
    """Create a folder or subfolder inside documents/. Body: {path: 'relative/path/to/folder'}"""
    raw_path = (body.get("path") or "").strip().strip("/\\")
    if not raw_path:
        raise HTTPException(status_code=400, detail="Folder path is required.")

    # Sanitize each segment
    segments = []
    for seg in raw_path.replace("\\", "/").split("/"):
        seg = seg.strip()
        safe = seg.lower().replace(" ", "_")
        if not safe or not all(c.isalnum() or c in ("_", "-") for c in safe):
            raise HTTPException(status_code=400, detail=f"Invalid folder name segment: '{seg}'")
        segments.append(safe)

    target = _DOCUMENTS_ROOT.joinpath(*segments).resolve()
    # Path traversal guard
    try:
        target.relative_to(_DOCUMENTS_ROOT.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Folder path escapes documents root.")

    target.mkdir(parents=True, exist_ok=True)
    rel = str(target.relative_to(_DOCUMENTS_ROOT))
    _log_audit("folder_create", path=rel)
    return {"status": "created", "path": rel, "name": target.name}


@router.get("/categories")
async def list_categories_detail(_: None = Depends(require_admin_key)):
    """List all categories with detailed stats: doc count, size, FAQ status."""
    if not _DOCUMENTS_ROOT.exists():
        return {"categories": []}

    vector_counts = _get_vector_db_info()
    cats = []
    for d in sorted(_DOCUMENTS_ROOT.iterdir()):
        if d.is_dir():
            files = [f for f in d.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS]
            total_size = sum(f.stat().st_size for f in files)
            has_faq = any(f.name.startswith("faq_") for f in files)
            total_chunks = sum(vector_counts.get(f.name, 0) for f in files)
            cats.append({
                "name": d.name,
                "doc_count": len(files),
                "total_size_bytes": total_size,
                "has_faq": has_faq,
                "total_chunks": total_chunks,
            })
    return {"categories": cats}


@router.post("/categories")
async def create_category(
    body: CategoryCreateRequest,
    _: None = Depends(require_admin_key),
):
    """Create a new category folder under documents/."""
    folder = _validate_category(body.name)
    _log_audit("category_create", category=folder.name)
    return {"status": "created", "category": folder.name}


@router.put("/categories/{name}")
async def rename_category(
    name: str,
    body: CategoryRenameRequest,
    _: None = Depends(require_admin_key),
):
    """Rename a category folder on disk and update ChromaDB metadata."""
    old_folder = _validate_category(name)
    if not old_folder.exists() or not old_folder.is_dir():
        raise HTTPException(status_code=404, detail=f"Category '{name}' not found.")

    raw_new = body.new_name.strip()
    safe_new = raw_new.lower().replace(" ", "_")
    if not all(c.isalnum() or c in ("_", "-") for c in safe_new):
        raise HTTPException(status_code=400, detail=f"Invalid new category name: '{body.new_name}'")

    new_folder = _DOCUMENTS_ROOT / safe_new
    if new_folder.exists() and new_folder != old_folder:
        raise HTTPException(status_code=400, detail=f"Category '{body.new_name}' already exists.")

    try:
        old_folder.rename(new_folder)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not rename category folder: {exc}")

    # Update metadata in ChromaDB
    try:
        from ingestion.embedder import get_collection
        collection = get_collection()
        results = collection.get(where={"category": old_folder.name})
        ids = results.get("ids") or []
        metadatas = results.get("metadatas") or []
        if ids:
            updated_meta = []
            for meta in metadatas:
                m = dict(meta)
                m["category"] = safe_new
                updated_meta.append(m)
            collection.update(ids=ids, metadatas=updated_meta)
    except Exception as exc:
        logger.warning("[ADMIN] Could not update ChromaDB category metadata: %s", exc)

    _log_audit("category_rename", old_category=old_folder.name, new_category=safe_new)
    return {"status": "renamed", "old_category": old_folder.name, "new_category": safe_new}


@router.delete("/categories/{name}")
async def delete_category(
    name: str,
    force: bool = Query(False, description="Delete folder and contents even if not empty"),
    _: None = Depends(require_admin_key),
):
    """Delete an empty category folder, or force delete folder and all vector chunks."""
    folder = _validate_category(name)
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=404, detail=f"Category '{name}' not found.")

    files = list(folder.iterdir())
    if files and not force:
        raise HTTPException(status_code=400, detail=f"Category '{name}' contains {len(files)} files. Delete the files first or pass force=true.")

    chunks_removed = 0
    for f in files:
        if f.is_file():
            chunks_removed += _delete_from_vectordb(f.name)
            try:
                f.unlink()
            except Exception:
                pass

    try:
        folder.rmdir()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not remove category directory: {exc}")

    _log_audit("category_delete", category=name, force=force, chunks_removed=chunks_removed)
    return {"status": "deleted", "category": name, "chunks_removed": chunks_removed}


@router.delete("/documents/{filename}")
async def delete_document(
    filename: str,
    _: None = Depends(require_admin_key),
):
    """Delete a document from disk and remove all its vector chunks from ChromaDB."""
    file_path = _find_file(filename)
    if file_path is None:
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found.")

    category = file_path.parent.name
    try:
        file_path.unlink()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not delete file: {exc}")

    chunks_deleted = _delete_from_vectordb(filename)
    _log_audit("delete", filename=filename, category=category, chunks_deleted=chunks_deleted)

    return {"status": "deleted", "filename": filename, "category": category, "chunks_deleted": chunks_deleted}


@router.get("/faqs")
async def list_faqs(
    category: Optional[str] = Query(None),
    _: None = Depends(require_admin_key),
):
    """List all FAQ entries stored in FAQ .txt files, optionally filtered by category."""
    categories = [category.strip()] if category else _get_categories()
    all_faqs = []
    for cat in categories:
        all_faqs.extend(_read_faq_entries(cat))
    return {"categories": _get_categories(), "faqs": all_faqs, "total": len(all_faqs)}


@router.post("/faqs")
async def add_faq(
    body: FAQCreateRequest,
    _: None = Depends(require_admin_key),
):
    """Add a new FAQ entry to a category's FAQ .txt file and re-ingest into ChromaDB."""
    category = body.category.strip().lower()
    _validate_category(category)

    existing_entries = _read_faq_entries(category)
    existing_ids = {e["faq_id"] for e in existing_entries}
    seq_num = len(existing_entries) + 1
    faq_id  = f"faq-{category}-{seq_num:03d}"
    while faq_id in existing_ids:
        seq_num += 1
        faq_id = f"faq-{category}-{seq_num:03d}"

    new_entry = {
        "faq_id":     faq_id,
        "category":   category,
        "question":   body.question.strip(),
        "answer":     body.answer.strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    existing_entries.append(new_entry)
    _write_faq_entries(category, existing_entries)
    chunks_updated = await _reingest_faq_file(category)
    _log_audit("faq_add", faq_id=faq_id, category=category,
               question=body.question[:100], chunks_updated=chunks_updated)

    return {"status": "created", "faq_id": faq_id, "category": category,
            "chunks_updated": chunks_updated, "entry": new_entry}


@router.delete("/faqs/{faq_id}")
async def delete_faq(
    faq_id:   str,
    category: str = Query(..., description="Category folder name"),
    _: None = Depends(require_admin_key),
):
    """Delete a specific FAQ entry by faq_id from a category's FAQ file and re-ingest."""
    cat     = category.strip().lower()
    entries = _read_faq_entries(cat)
    updated = [e for e in entries if e.get("faq_id") != faq_id]

    if len(updated) == len(entries):
        raise HTTPException(status_code=404, detail=f"FAQ '{faq_id}' not found in '{cat}'.")

    _write_faq_entries(cat, updated)

    if updated:
        chunks_updated = await _reingest_faq_file(cat)
    else:
        faq_path = _faq_file_path(cat)
        if faq_path.exists():
            faq_path.unlink()
        _delete_from_vectordb(faq_path.name)
        chunks_updated = 0

    _log_audit("faq_delete", faq_id=faq_id, category=cat, chunks_updated=chunks_updated)
    return {"status": "deleted", "faq_id": faq_id, "category": cat,
            "remaining": len(updated), "chunks_updated": chunks_updated}


@router.put("/faqs/{faq_id}")
async def update_faq(
    faq_id:   str,
    body:     FAQUpdateRequest,
    category: str = Query(..., description="Current category folder name"),
    _: None = Depends(require_admin_key),
):
    """Update an existing FAQ entry by faq_id and re-ingest into ChromaDB."""
    old_cat = category.strip()
    new_cat = body.category.strip() if body.category else old_cat

    entries = _read_faq_entries(old_cat)
    found_idx = -1
    for i, e in enumerate(entries):
        if e.get("faq_id") == faq_id:
            found_idx = i
            break

    if found_idx == -1:
        raise HTTPException(status_code=404, detail=f"FAQ '{faq_id}' not found in category '{old_cat}'.")

    entry = entries[found_idx]
    entry["question"] = body.question.strip()
    entry["answer"] = body.answer.strip()
    entry["updated_at"] = datetime.now(timezone.utc).isoformat()

    if new_cat.lower() != old_cat.lower():
        _validate_category(new_cat)
        entry["category"] = new_cat
        entries.pop(found_idx)
        _write_faq_entries(old_cat, entries)
        await _reingest_faq_file(old_cat)

        new_entries = _read_faq_entries(new_cat)
        new_entries.append(entry)
        _write_faq_entries(new_cat, new_entries)
        chunks_updated = await _reingest_faq_file(new_cat)
    else:
        _write_faq_entries(old_cat, entries)
        chunks_updated = await _reingest_faq_file(old_cat)

    _log_audit("faq_update", faq_id=faq_id, category=new_cat, old_category=old_cat,
               question=body.question[:100], chunks_updated=chunks_updated)

    return {
        "status": "updated",
        "faq_id": faq_id,
        "category": new_cat,
        "chunks_updated": chunks_updated,
        "entry": entry,
    }


@router.post("/faqs/batch")
async def batch_import_faqs(
    body: FAQBatchImportRequest,
    _: None = Depends(require_admin_key),
):
    """Import multiple FAQs at once and re-ingest affected categories."""
    added_count = 0
    affected_categories = set()

    for item in body.entries:
        cat = item.category.strip()
        if not cat:
            continue
        _validate_category(cat)
        entries = _read_faq_entries(cat)
        existing_ids = {e["faq_id"] for e in entries}
        seq = len(entries) + 1
        faq_id = f"faq-{cat.lower()}-{seq:03d}"
        while faq_id in existing_ids:
            seq += 1
            faq_id = f"faq-{cat.lower()}-{seq:03d}"

        new_entry = {
            "faq_id": faq_id,
            "category": cat.lower(),
            "question": item.question.strip(),
            "answer": item.answer.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        entries.append(new_entry)
        _write_faq_entries(cat, entries)
        affected_categories.add(cat)
        added_count += 1

    total_chunks = 0
    for cat in affected_categories:
        total_chunks += await _reingest_faq_file(cat)

    _log_audit("faq_batch_import", count=added_count, categories=list(affected_categories))
    return {
        "status": "imported",
        "count": added_count,
        "categories_updated": len(affected_categories),
        "chunks_updated": total_chunks,
    }


@router.get("/analytics")
async def get_admin_analytics(
    limit: int = Query(1000, ge=1, le=10000),
    days: Optional[int] = Query(None, ge=1, le=365),
    _: None = Depends(require_admin_key),
):
    """Full analytics dashboard: query stats, escalations, knowledge gaps, KB stats, audit log."""
    from api.analytics import get_analytics_summary, get_auto_resolved_records
    from rag.retriever import get_db_stats

    analytics     = get_analytics_summary(limit=limit, days=days)
    auto_resolved = get_auto_resolved_records(limit=50)
    db_stats      = get_db_stats()

    audit_entries = []
    if _AUDIT_FILE.exists():
        try:
            with open(_AUDIT_FILE, "r", encoding="utf-8") as f:
                lines = f.readlines()
            for line in reversed(lines[-50:]):
                line = line.strip()
                if line:
                    try:
                        audit_entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except Exception:
            pass

    return {
        **analytics,
        "auto_resolved_count":  len(auto_resolved),
        "auto_resolved_recent": auto_resolved[:10],
        "kb_stats": {
            "total_chunks": db_stats.get("total_chunks", 0),
            "categories":   db_stats.get("categories", []),
            "documents":    db_stats.get("documents", []),
        },
        "admin_audit_recent": audit_entries[:20],
    }


@router.post("/restart")
async def restart_server(_: None = Depends(require_admin_key)):
    """Gracefully restart the backend server process."""
    _log_audit("server_restart")

    def _restart_worker():
        time.sleep(0.8)
        try:
            creationflags = 0
            if sys.platform == "win32":
                creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS
            subprocess.Popen(
                [sys.executable, str(_PROJECT_ROOT / "run.py")],
                cwd=str(_PROJECT_ROOT),
                creationflags=creationflags,
                close_fds=True,
            )
        except Exception as exc:
            logger.error("[ADMIN] Could not spawn new server process: %s", exc)
        finally:
            os._exit(0)

    threading.Thread(target=_restart_worker, daemon=True).start()
    return {
        "status": "restarting",
        "message": "Server process restart initiated. Reconnecting in 3–5 seconds...",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Notice Board Management Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/notices")
async def list_admin_notices(
    active_only: bool = Query(False, description="Filter only active notices"),
    category: Optional[str] = Query(None, description="Filter by category"),
    _: None = Depends(require_admin_key),
):
    """List all campus notices with full details and analytics for administration."""
    from api.notices import get_notice_engagement, NOTICE_EVENTS
    notices = get_notices(active_only=active_only, category=category)
    stats = get_notices_stats()
    engagement = get_notice_engagement()
    empty = {e: 0 for e in NOTICE_EVENTS}
    for n in notices:
        n["engagement"] = engagement.get(n.get("id"), dict(empty))
    totals = engagement.get("_totals", dict(empty))
    stats["engagement"] = totals
    stats["tickets_prevented"] = totals.get("resolved", 0)
    return {
        "notices": notices,
        "stats": stats,
    }


@router.post("/notices/test-match")
async def test_notice_match(
    payload: NoticeTestMatchRequest,
    _: None = Depends(require_admin_key),
):
    """
    Try a sample student message against a notice draft (unsaved form values) before
    publishing: score, matched words, and whether it would show the typing banner or
    be offered to the AI. Also reports which LIVE notice currently wins the banner.
    """
    from rag.notice_matcher import (
        match_notices, best_banner_notice, is_safety_report, BANNER_MIN_SCORE, AI_MIN_SCORE,
    )
    draft = {
        "id": payload.notice_id or "__draft__",
        "title": payload.title,
        "summary": payload.summary,
        "content": payload.content,
        "keywords": [k.strip() for k in (payload.keywords or []) if k and k.strip()],
        "intercept_rms": True,
        "priority": "important",
    }
    safety = is_safety_report(payload.query)
    hits = match_notices(payload.query, [draft], min_score=1, limit=1)
    score = hits[0]["match_score"] if hits else 0
    matched = hits[0]["matched_terms"] if hits else []

    live = [n for n in get_live_notices() if n.get("id") != payload.notice_id]
    current = best_banner_notice(payload.query, live)
    return {
        "score": score,
        "matched_terms": matched,
        "banner_threshold": BANNER_MIN_SCORE,
        "ai_threshold": AI_MIN_SCORE,
        "would_show_banner": (not safety) and score >= BANNER_MIN_SCORE,
        "would_offer_to_ai": (not safety) and score >= AI_MIN_SCORE,
        "safety_report": safety,
        "competing_live_notice": (
            {"id": current["id"], "title": current.get("title", ""), "score": current["match_score"]}
            if current else None
        ),
    }


@router.post("/test-query")
async def ai_test_query(
    payload: AiTestQueryRequest,
    _: None = Depends(require_admin_key),
):
    """
    AI test console: run a sample student request exactly like the RMS form does and
    show what the AI saw — retrieved passages with scores (and which passed the
    relevance cut), the answer, confidence, suggested department, and the notices
    the student would see while typing. Not logged to analytics.
    """
    from rag.classifier import classify_and_answer
    from rag.notice_matcher import best_banner_notice, related_notices, is_safety_report

    text = f"{payload.subject} {payload.description}".strip()
    live = get_live_notices()
    banner = best_banner_notice(text, live)
    related = related_notices(text, live, exclude_ids=[banner["id"]] if banner else [])

    started = time.perf_counter()
    try:
        result = await asyncio.to_thread(classify_and_answer, payload.subject, payload.description or payload.subject)
    except Exception as exc:
        logger.error("[ADMIN TEST] classify_and_answer failed: %s", exc)
        raise HTTPException(status_code=500, detail="The AI check failed. See the server log.")
    elapsed_ms = round((time.perf_counter() - started) * 1000)

    cat = result.get("category") or {}
    return {
        "answer": result.get("answer", ""),
        "confidence": result.get("confidence", "low"),
        "sources": result.get("sources") or [],
        "blocked": bool(result.get("blocked")),
        "needs_manual_selection": bool(cat.get("needs_manual_selection")),
        "category": {
            "master_category": cat.get("master_category", ""),
            "category": cat.get("category", ""),
            "sub_category": cat.get("sub_category", ""),
            "dealing_official": cat.get("dealing_official", ""),
            "official_code": cat.get("official_code", ""),
            "reasoning": cat.get("reasoning", ""),
        },
        "debug": result.get("debug") or {},
        "notices": {
            "safety_report": is_safety_report(text),
            "banner": {"id": banner["id"], "title": banner.get("title", ""), "score": banner.get("match_score"),
                       "matched_terms": banner.get("matched_terms", [])} if banner else None,
            "related": [{"id": n["id"], "title": n.get("title", ""), "matched_terms": n.get("matched_terms", [])}
                        for n in related],
        },
        "elapsed_ms": elapsed_ms,
    }


@router.post("/notices")
async def create_admin_notice(
    payload: NoticeCreateRequest,
    _: None = Depends(require_admin_key),
):
    """Create a new campus notice to inform students and intercept redundant RMS requests."""
    try:
        new_notice = create_notice(payload.model_dump())
        _log_audit("notice_create", detail=f"Created notice: '{new_notice.get('title')}' [{new_notice.get('id')}]")
        return {
            "status": "created",
            "notice": new_notice,
        }
    except Exception as exc:
        logger.error("[ADMIN] Failed to create notice: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@router.put("/notices/{notice_id}")
async def update_admin_notice(
    notice_id: str,
    payload: NoticeUpdateRequest,
    _: None = Depends(require_admin_key),
):
    """Update an existing campus notice."""
    updated = update_notice(notice_id, payload.model_dump(exclude_unset=True))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    _log_audit("notice_update", detail=f"Updated notice: '{updated.get('title')}' [{notice_id}]")
    return {
        "status": "updated",
        "notice": updated,
    }


@router.delete("/notices/{notice_id}")
async def delete_admin_notice(
    notice_id: str,
    _: None = Depends(require_admin_key),
):
    """Delete a campus notice."""
    deleted = delete_notice(notice_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    _log_audit("notice_delete", detail=f"Deleted notice [{notice_id}]")
    return {
        "status": "deleted",
        "notice_id": notice_id,
    }


@router.post("/notices/{notice_id}/toggle")
async def toggle_admin_notice(
    notice_id: str,
    _: None = Depends(require_admin_key),
):
    """Toggle a notice active/inactive state."""
    toggled = toggle_notice(notice_id)
    if not toggled:
        raise HTTPException(status_code=404, detail=f"Notice '{notice_id}' not found.")
    state_str = "activated" if toggled.get("is_active") else "deactivated"
    _log_audit("notice_toggle", detail=f"{state_str.capitalize()} notice: '{toggled.get('title')}' [{notice_id}]")
    return {
        "status": "toggled",
        "is_active": toggled.get("is_active"),
        "notice": toggled,
    }

