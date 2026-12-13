"""Shared Gemini client helper with automatic fallback across Flash models on 429/503."""
from __future__ import annotations

import logging
from typing import Any

from google import genai
from google.genai import errors, types

from backend.config import settings

logger = logging.getLogger(__name__)

_FALLBACK_MODELS = (
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-pro",
)


def get_client() -> genai.Client:
    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )


def generate_json(client: genai.Client, contents: Any) -> str:
    """Call Gemini with JSON output mode, falling back to alternate Flash models on 404/429/503."""
    candidates = [settings.gemini_model] + [
        m for m in _FALLBACK_MODELS if m != settings.gemini_model
    ]
    last_exc: Exception | None = None
    for model_name in candidates:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            text = response.text or ""
            logger.info("Gemini model %s returned %d chars.", model_name, len(text))
            return text
        except errors.APIError as exc:
            if exc.code in (404, 429, 503, 504):
                logger.warning("Model %s returned %s; trying fallback.", model_name, exc.code)
                last_exc = exc
                continue
            raise
    if last_exc:
        raise last_exc
    return ""
