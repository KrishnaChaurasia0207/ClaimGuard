"""
PDF / image utility helpers.
"""
from __future__ import annotations

import io

import pdfplumber


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract all text from a PDF. Falls back to empty string per page if OCR needed."""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = []
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                pages.append(text)
        return "\n".join(pages)


def pdf_has_extractable_text(pdf_bytes: bytes) -> bool:
    """Return True if the PDF has embedded text (not a pure scan)."""
    text = extract_text_from_pdf(pdf_bytes)
    return len(text.strip()) > 50


def get_page_images(pdf_bytes: bytes, max_pages: int = 5) -> list[bytes]:
    """
    Render up to `max_pages` pages of a PDF to JPEG images for multimodal LLM upload.
    """
    try:
        import pymupdf

        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        images: list[bytes] = []
        for page in doc[:max_pages]:
            pix = page.get_pixmap(dpi=150)
            images.append(pix.tobytes("jpeg"))
        return images
    except Exception:
        return []


def get_first_page_image(pdf_bytes: bytes) -> bytes:
    """Render the first page of a PDF to a JPEG image."""
    images = get_page_images(pdf_bytes, max_pages=1)
    return images[0] if images else b""
