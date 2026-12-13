"""
Bill Extractor Service
----------------------
Uses Gemini Flash (multimodal) to extract structured line items from a
hospital bill provided as raw text or a base-64 encoded image.
"""
from __future__ import annotations

import io
import json
import logging
import re

from google.genai import types
from PIL import Image, ImageOps

from backend.database.schemas import LineItem
from backend.utils.gemini_client import generate_json, get_client

logger = logging.getLogger(__name__)
_client = get_client()

_SYSTEM_PROMPT = """You are an expert medical billing specialist.
Extract EVERY billable line item or charge category from the hospital/medical bill provided.

Return a JSON array where each element has these fields:
  - description  (string)  : item, service, medicine, or charge category name
  - amount       (number)  : unit cost or line amount as a plain number (no currency symbols or commas; if unit rate * quantity is shown, set amount=unit rate and quantity=qty, otherwise quantity=1 and amount=line amount)
  - quantity     (integer) : quantity billed (default 1)
  - cpt_code     (string|null) : CPT / HSN / procedure code if visible, else null
  - category     (string)  : one of ["Procedure", "Room", "Pharmacy", "Lab", "Consumable", "Other"]
  - confidence_note (string|null) : "low" if you are unsure about this item, else null

IMPORTANT:
- Return ONLY a valid JSON array — no markdown fences, no commentary.
- Extract charges regardless of currency (INR, USD, etc.) or layout (tabular, summary, receipt, or handwritten).
- If the bill only lists department/category totals (e.g. "Room Charges", "Pharmacy", "Lab Investigations") without sub-items, extract those charge lines!
- Only skip the final Grand Total / Net Payable / Amount Paid summary row if individual lines above it already add up to it; if there is only a single total charge on the receipt, extract it as one item.
"""


def _normalize_image(image_bytes: bytes, mime_type: str) -> tuple[bytes, str]:
    """Fix EXIF orientation and resize oversized phone photos for reliable vision OCR."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.thumbnail((2048, 2048))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        return buf.getvalue(), "image/jpeg"
    except Exception:
        return image_bytes, mime_type


def extract_line_items_from_text(bill_text: str) -> list[LineItem]:
    """Extract line items from plain text (post-OCR or native-text PDF)."""
    prompt = f"{_SYSTEM_PROMPT}\n\nHOSPITAL BILL TEXT:\n{bill_text}"
    raw = generate_json(_client, prompt)
    logger.info("Bill extraction (text) raw response preview: %s", raw[:300])
    return _parse_response(raw)


def extract_line_items_from_images(images: list[bytes], mime_type: str = "image/jpeg") -> list[LineItem]:
    """Extract line items from one or more bill page images."""
    if not images:
        return []
    parts = []
    for img_bytes in images:
        norm_bytes, norm_mime = _normalize_image(img_bytes, mime_type)
        parts.append(types.Part.from_bytes(data=norm_bytes, mime_type=norm_mime))
    raw = generate_json(_client, [_SYSTEM_PROMPT, *parts])
    logger.info("Bill extraction (images=%d) raw response preview: %s", len(images), raw[:300])
    return _parse_response(raw)


def extract_line_items_from_image(image_bytes: bytes, mime_type: str = "image/jpeg") -> list[LineItem]:
    """Extract line items from a single image (scanned bill or photo)."""
    return extract_line_items_from_images([image_bytes], mime_type=mime_type)


def _parse_response(raw: str) -> list[LineItem]:
    """Parse LLM response text → list of LineItem, tolerating minor formatting issues."""
    cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
    if not cleaned:
        return []
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            list_val = next((v for v in data.values() if isinstance(v, list)), None)
            data = list_val if list_val is not None else [data]
        items: list[LineItem] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            raw_amt = item.get("amount", 0)
            if isinstance(raw_amt, str):
                raw_amt = re.sub(r"[^\d.]", "", raw_amt) or "0"
            item["amount"] = float(raw_amt)
            raw_qty = item.get("quantity")
            item["quantity"] = int(raw_qty) if raw_qty is not None else 1
            items.append(LineItem(**item))
        return items
    except Exception as exc:
        raise ValueError(f"Failed to parse LLM bill extraction response: {exc}\nRaw: {raw[:500]}")
