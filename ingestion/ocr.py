"""
ingestion/ocr.py

OCR support for scanned PDFs and image-based documents.
Uses pytesseract + pdf2image.

REQUIREMENT: Tesseract must be installed on the system.
  Windows: https://github.com/UB-Mannheim/tesseract/wiki
  After install, add to PATH or set TESSERACT_CMD in .env
"""

import os
from typing import Optional

try:
    import pytesseract
    from pdf2image import convert_from_path
    from PIL import Image
    _OCR_AVAILABLE = True
except ImportError:
    _OCR_AVAILABLE = False


# If Tesseract is not on PATH, set the full path here or in .env
TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
if TESSERACT_CMD and _OCR_AVAILABLE:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD


def is_ocr_available() -> bool:
    """Check if OCR dependencies are installed."""
    return _OCR_AVAILABLE


def pdf_to_text_via_ocr(
    file_path: str,
    pages: Optional[list[int]] = None,
    dpi: int = 300,
    lang: str = "eng",
) -> str:
    """
    Convert a PDF (or specific pages) to images and extract text via OCR.

    Args:
        file_path: Path to the PDF file.
        pages:     0-indexed list of page numbers to OCR. None = all pages.
        dpi:       Image resolution for OCR (higher = more accurate, slower).
        lang:      Tesseract language code. 'eng' for English.

    Returns:
        Extracted text as a single string.
    """
    if not _OCR_AVAILABLE:
        print(
            "[OCR] pytesseract/pdf2image not installed. "
            "Install with: pip install pytesseract pdf2image Pillow\n"
            "Also install Tesseract: https://github.com/UB-Mannheim/tesseract/wiki"
        )
        return ""

    try:
        extracted_parts = []

        if pages:
            # Sparse page list — OCR each page individually.
            # Using first_page/last_page would OCR ALL pages in the range,
            # including non-scanned ones, which is slow and wrong.
            for page_num in sorted(pages):
                page_images = convert_from_path(
                    file_path,
                    dpi=dpi,
                    first_page=page_num + 1,   # pdf2image is 1-indexed
                    last_page=page_num + 1,
                )
                if page_images:
                    text = pytesseract.image_to_string(page_images[0], lang=lang).strip()
                    if text:
                        extracted_parts.append(text)
        else:
            # All pages
            images = convert_from_path(file_path, dpi=dpi)
            for img in images:
                text = pytesseract.image_to_string(img, lang=lang).strip()
                if text:
                    extracted_parts.append(text)

        return "\n\n".join(extracted_parts)

    except Exception as e:
        print(f"[OCR] Failed on {file_path}: {e}")
        return ""


def image_to_text(image_path: str, lang: str = "eng") -> str:
    """
    Extract text from a standalone image file (PNG, JPG, TIFF, etc.).
    """
    if not _OCR_AVAILABLE:
        return ""

    try:
        img = Image.open(image_path)
        return pytesseract.image_to_string(img, lang=lang).strip()
    except Exception as e:
        print(f"[OCR] Failed on image {image_path}: {e}")
        return ""
