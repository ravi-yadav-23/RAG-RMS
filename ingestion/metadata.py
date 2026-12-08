"""
ingestion/metadata.py

Infers and attaches metadata to each document chunk before storing in ChromaDB.

Metadata stored per chunk:
    doc_name       - Human-readable document name (from filename)
    doc_type       - policy | form | notice | guideline | schedule | other
    category       - top-level folder under documents/ (academic, hostel, placements, …);
                     keyword guess only for files outside documents/
    file_path      - Absolute path to source file
    file_name      - Just the filename
    academic_year  - Extracted from filename/path (e.g. "2026")
    chunk_index    - 0-based index of this chunk within the document
    doc_hash       - MD5 of the original file (for dedup)
    page_count     - Total pages in the source doc (if known)
"""

import os
import re
from pathlib import Path
from typing import Optional


# ─────────────────────────────────────────────────────────────────────────────
# Category keyword mapping
# ─────────────────────────────────────────────────────────────────────────────

_CATEGORY_KEYWORDS = {
    "hostel":       ["hostel", "dormitory", "residence", "room", "warden"],
    "fees":         ["fee", "fees", "payment", "tuition", "refund", "challan", "due"],
    "examination":  ["exam", "examination", "result", "grade", "reappear", "backlog", "paper"],
    "scholarships": ["scholarship", "stipend", "grant", "financial aid", "merit"],
    "academic":     [
        "attendance", "credit", "course", "curriculum", "syllabus",
        "registration", "semester", "academic", "cgpa", "sgpa", "degree",
        "leave", "ums", "lms", "placement",
    ],
    "general":      [],  # fallback
}

_DOC_TYPE_KEYWORDS = {
    "policy":     ["policy", "policies", "rule", "rules", "regulation"],
    "form":       ["form", "application", "request form"],
    "notice":     ["notice", "circular", "notification", "announcement"],
    "guideline":  ["guideline", "guidelines", "instruction", "manual"],
    "schedule":   ["schedule", "timetable", "calendar", "dates"],
}


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def build_chunk_metadata(
    chunk_index: int,
    doc_info: dict,
    folder_hint: Optional[str] = None,
) -> dict:
    """
    Build a metadata dict for a single chunk.

    Args:
        chunk_index:  0-based position of this chunk in the document.
        doc_info:     dict returned by ingestion/loader.py (load_document).
        folder_hint:  The subfolder name (e.g. "hostel") if available.

    Returns:
        Flat dict with string values (ChromaDB requires string metadata values).
    """
    file_name = doc_info["file_name"]
    file_path = doc_info["file_path"]

    doc_name   = _infer_doc_name(file_name)
    doc_type   = _infer_doc_type(file_name)
    category   = _infer_category(file_name, file_path, folder_hint)
    acad_year  = _infer_academic_year(file_name, file_path)

    return {
        "doc_name":      doc_name,
        "doc_type":      doc_type,
        "category":      category,
        "file_path":     file_path,
        "file_name":     file_name,
        "academic_year": acad_year,
        "chunk_index":   str(chunk_index),
        "doc_hash":      doc_info.get("doc_hash", ""),
        "page_count":    str(doc_info.get("page_count") or ""),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Inference helpers
# ─────────────────────────────────────────────────────────────────────────────

def _infer_doc_name(file_name: str) -> str:
    """Convert filename to a clean human-readable name."""
    stem = Path(file_name).stem
    # Replace underscores/hyphens with spaces and title-case
    name = stem.replace("_", " ").replace("-", " ")
    return name.title()


def _infer_doc_type(file_name: str) -> str:
    """Classify doc type from filename keywords."""
    lower = file_name.lower()
    for doc_type, keywords in _DOC_TYPE_KEYWORDS.items():
        if any(kw in lower for kw in keywords):
            return doc_type
    return "other"


def _documents_root() -> Path:
    import config
    root = config.DOCUMENTS_ROOT or (Path(__file__).resolve().parents[1] / "documents")
    return Path(root).resolve()


def _infer_category(
    file_name: str,
    file_path: str,
    folder_hint: Optional[str],
) -> str:
    """
    Infer category from:
    1. The top-level folder under documents/ (most reliable — the admin placed it
       there intentionally, and the admin panel treats folder name == category).
       Any folder name is accepted, e.g. documents/Placements → "placements".
    2. A known category name inside the path (files outside documents/)
    3. Keywords in the filename
    """
    # Priority 1: explicit folder hint, or the first folder below documents/
    if not folder_hint:
        try:
            rel = Path(file_path).resolve().relative_to(_documents_root())
            if len(rel.parts) > 1:
                folder_hint = rel.parts[0]
        except (ValueError, OSError):
            pass
    if folder_hint and folder_hint.strip():
        return folder_hint.strip().lower().replace(" ", "_")

    # Priority 2: folder in path
    path_parts = Path(file_path).parts
    for part in reversed(path_parts[:-1]):   # ignore filename itself
        for cat in _CATEGORY_KEYWORDS:
            if cat in part.lower():
                return cat

    # Priority 3: keywords in filename
    lower_name = file_name.lower()
    for cat, keywords in _CATEGORY_KEYWORDS.items():
        if keywords and any(kw in lower_name for kw in keywords):
            return cat

    return "general"


def _infer_academic_year(file_name: str, file_path: str) -> str:
    """Extract 4-digit year from filename or path. Prefers most recent."""
    text = file_name + " " + file_path
    years = re.findall(r"\b(20\d{2})\b", text)
    if years:
        return max(years)   # most recent year wins
    return ""
