"""
ingestion/loader.py

Loads raw text from any supported document type.
Supported: PDF (text + scanned/OCR), DOCX, XLSX, PPTX, HTML, TXT
Not supported: .doc (legacy binary OLE format — convert to .docx first)

Deduplication uses SHA-256 (not MD5) for file hashing.
"""

import os
import hashlib
from pathlib import Path
from typing import Optional

import logging

logger = logging.getLogger(__name__)

# ── Per-format imports (graceful fallback if a lib is missing) ────────────────
try:
    import pymupdf4llm
    _PYMUPDF4LLM_OK = True
except ImportError:
    _PYMUPDF4LLM_OK = False

try:
    from pypdf import PdfReader
    _PDF_OK = True
except ImportError:
    _PDF_OK = False

try:
    from docx import Document as DocxDocument
    _DOCX_OK = True
except ImportError:
    _DOCX_OK = False

try:
    import openpyxl
    _XLSX_OK = True
except ImportError:
    _XLSX_OK = False

try:
    from pptx import Presentation
    _PPTX_OK = True
except ImportError:
    _PPTX_OK = False

try:
    from bs4 import BeautifulSoup
    _BS4_OK = True
except ImportError:
    _BS4_OK = False

from ingestion.ocr import pdf_to_text_via_ocr



# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def load_document(file_path: str) -> dict:
    """
    Load a document and return:
    {
        "text":      str,          # full extracted text
        "file_path": str,
        "file_name": str,
        "extension": str,
        "doc_hash":  str,          # md5 of file bytes (for dedup)
        "page_count": int | None,
    }
    Returns None if the format is unsupported.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = path.suffix.lower()
    doc_hash = _file_hash(file_path)

    loaders = {
        ".pdf":  _load_pdf,
        ".docx": _load_docx,
        # .doc is the legacy OLE binary format — python-docx cannot open it.
        # Convert to .docx using LibreOffice or Word before ingesting.
        ".xlsx": _load_xlsx,
        ".xls":  _load_xlsx,
        ".pptx": _load_pptx,
        ".ppt":  _load_pptx,
        ".html": _load_html,
        ".htm":  _load_html,
        ".txt":  _load_txt,
    }

    loader = loaders.get(ext)
    if loader is None:
        if ext == ".doc":
            print(
                f"[LOADER] .doc (legacy binary) is not supported: {path.name}\n"
                "        Convert to .docx: open in Word or LibreOffice → Save As → .docx"
            )
        else:
            print(f"[LOADER] Unsupported format: {ext} ({path.name}) — skipped")
        return None

    text, page_count = loader(file_path)
    text = _clean_text(text)

    return {
        "text":       text,
        "file_path":  str(path.resolve()),
        "file_name":  path.name,
        "extension":  ext,
        "doc_hash":   doc_hash,
        "page_count": page_count,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Format-specific loaders
# ─────────────────────────────────────────────────────────────────────────────

def _load_pdf(file_path: str) -> tuple[str, int]:
    """
    Load PDF using layout-aware Markdown extraction (pymupdf4llm).
    Preserves tables, column alignments, headings, and formatting.
    Falls back to pypdf and OCR if necessary.
    """
    # 1. Try SOTA pymupdf4llm markdown extraction
    if _PYMUPDF4LLM_OK:
        try:
            import fitz
            doc = fitz.open(file_path)
            page_count = len(doc)
            doc.close()

            md_text = pymupdf4llm.to_markdown(file_path)
            if md_text and len(md_text.strip()) >= 50:
                logger.info("[LOADER] Extracted structured markdown via pymupdf4llm (%d pages): %s", page_count, file_path)
                return md_text, page_count
        except Exception as exc:
            logger.warning("[LOADER] pymupdf4llm extraction failed (%s), falling back to pypdf: %s", exc, file_path)

    # 2. Fallback to pypdf
    if not _PDF_OK:
        raise ImportError("pypdf not installed. Run: pip install pypdf")

    reader = PdfReader(file_path)
    pages_text = []
    scanned_pages = []

    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        text = text.strip()
        if len(text) < 50:                    # likely scanned
            scanned_pages.append(i)
        else:
            pages_text.append(text)

    if scanned_pages:
        logger.info("[LOADER] PDF has %d scanned page(s) — using OCR: %s", len(scanned_pages), file_path)
        ocr_text = pdf_to_text_via_ocr(file_path, pages=scanned_pages)
        pages_text.append(ocr_text)

    return "\n\n".join(pages_text), len(reader.pages)



def _load_docx(file_path: str) -> tuple[str, None]:
    """Extract text from .docx including paragraphs, nested tables, and headers/footers."""
    if not _DOCX_OK:
        raise ImportError("python-docx not installed. Run: pip install python-docx")

    doc = DocxDocument(file_path)
    parts = []

    # ── Main body paragraphs ────────────────────────────────────────────────
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text.strip())

    # ── Tables (including nested) ────────────────────────────────────────────
    def _extract_table(table) -> list[str]:
        rows = []
        for row in table.rows:
            row_text = " | ".join(
                cell.text.strip() for cell in row.cells if cell.text.strip()
            )
            if row_text:
                rows.append(row_text)
            for cell in row.cells:
                for nested in cell.tables:
                    rows.extend(_extract_table(nested))
        return rows

    for table in doc.tables:
        parts.extend(_extract_table(table))

    # ── Headers and Footers ─────────────────────────────────────────────────
    for section in doc.sections:
        for header in (section.header, section.first_page_header, section.even_page_header):
            if header:
                for p in header.paragraphs:
                    if p.text.strip():
                        parts.append(p.text.strip())
        for footer in (section.footer, section.first_page_footer, section.even_page_footer):
            if footer:
                for p in footer.paragraphs:
                    if p.text.strip():
                        parts.append(p.text.strip())

    return "\n\n".join(parts), None


def _load_xlsx(file_path: str) -> tuple[str, None]:
    if not _XLSX_OK:
        raise ImportError("openpyxl not installed. Run: pip install openpyxl")

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    all_text = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        all_text.append(f"[Sheet: {sheet_name}]")
        for row in ws.iter_rows(values_only=True):
            row_values = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if row_values:
                all_text.append(" | ".join(row_values))

    wb.close()
    return "\n".join(all_text), None


def _load_pptx(file_path: str) -> tuple[str, int]:
    if not _PPTX_OK:
        raise ImportError("python-pptx not installed. Run: pip install python-pptx")

    prs = Presentation(file_path)
    slides_text = []

    for i, slide in enumerate(prs.slides):
        slide_parts = [f"[Slide {i + 1}]"]
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                slide_parts.append(shape.text.strip())
        slides_text.append("\n".join(slide_parts))

    return "\n\n".join(slides_text), len(prs.slides)


def _load_html(file_path: str) -> tuple[str, None]:
    if not _BS4_OK:
        raise ImportError("beautifulsoup4 not installed. Run: pip install beautifulsoup4")

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        soup = BeautifulSoup(f.read(), "lxml")

    # Remove script/style tags
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    return text, None


def _load_txt(file_path: str) -> tuple[str, None]:
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read(), None


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _file_hash(file_path: str) -> str:
    """SHA-256 hash of file bytes — used for deduplication."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _clean_text(text: str) -> str:
    """Remove excessive whitespace while preserving paragraph structure."""
    import re
    # Collapse multiple blank lines into one
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Remove weird unicode artifacts common in PDFs
    text = text.replace("\x00", "").replace("\ufffd", "")
    # Collapse multiple spaces (but not newlines)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()
