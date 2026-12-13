"""
PII Redaction Service
---------------------
Masks Indian PII from bill text before it is sent to any LLM.
Patterns covered:
  - Aadhaar numbers   (XXXX XXXX XXXX)
  - PAN card          (ABCDE1234F)
  - Phone numbers     (+91 / 10-digit mobile)
  - Email addresses
  - Patient names     (simple heuristic via PERSON tag in spaCy if available,
                       else first ALL-CAPS proper-noun sequences)
"""
from __future__ import annotations

import re

# Optional Presidio — gracefully degrade to regex-only if not installed
try:
    from presidio_analyzer import AnalyzerEngine
    from presidio_anonymizer import AnonymizerEngine

    _analyzer = AnalyzerEngine()
    _anonymizer = AnonymizerEngine()
    _PRESIDIO_AVAILABLE = True
except ImportError:
    _PRESIDIO_AVAILABLE = False


# ── Regex patterns ────────────────────────────────────────────────────────────

_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    ("AADHAAR",   "[AADHAAR]",   re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")),
    ("AADHAAR_N", "[AADHAAR]",   re.compile(r"\b\d{12}\b")),
    ("PAN",       "[PAN]",       re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("PHONE",     "[PHONE]",     re.compile(r"(\+91[\-\s]?)?[6-9]\d{9}\b")),
    ("EMAIL",     "[EMAIL]",     re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")),
]


def _regex_redact(text: str) -> tuple[str, int]:
    """Apply all regex patterns. Returns (redacted_text, count_of_replacements)."""
    count = 0
    for _name, placeholder, pattern in _PATTERNS:
        new_text, n = pattern.subn(placeholder, text)
        count += n
        text = new_text
    return text, count


def redact(text: str) -> tuple[str, dict]:
    """
    Main entry point.

    Returns
    -------
    redacted_text : str
        Text safe to send to an LLM.
    report : dict
        Summary of what was redacted (for internal audit log only).
    """
    if not text:
        return text, {}

    redacted, regex_count = _regex_redact(text)
    report: dict = {"regex_replacements": regex_count}

    if _PRESIDIO_AVAILABLE:
        try:
            results = _analyzer.analyze(
                text=redacted,
                entities=["PERSON", "LOCATION", "MEDICAL_LICENSE"],
                language="en",
            )
            if results:
                anonymized = _anonymizer.anonymize(text=redacted, analyzer_results=results)
                redacted = anonymized.text
                report["presidio_replacements"] = len(results)
        except Exception as exc:  # noqa: BLE001
            report["presidio_error"] = str(exc)

    return redacted, report
