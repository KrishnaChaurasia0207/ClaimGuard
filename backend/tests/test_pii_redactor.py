"""
Unit tests for PII redactor service.
"""
import pytest
from backend.services.pii_redactor import redact


@pytest.mark.parametrize("raw,expected_absent", [
    # Aadhaar with spaces
    ("Patient Aadhaar: 1234 5678 9012", "1234 5678 9012"),
    # Aadhaar without spaces
    ("ID: 123456789012", "123456789012"),
    # PAN card
    ("PAN: ABCDE1234F", "ABCDE1234F"),
    # Phone number
    ("Call 9876543210 for queries", "9876543210"),
    # Email
    ("Email: patient@gmail.com", "patient@gmail.com"),
])
def test_pii_patterns_are_redacted(raw, expected_absent):
    redacted, report = redact(raw)
    assert expected_absent not in redacted
    assert report["regex_replacements"] >= 1


def test_empty_string():
    redacted, report = redact("")
    assert redacted == ""


def test_clean_text_unchanged():
    text = "Consultation fee for general medicine."
    redacted, report = redact(text)
    assert "Consultation fee" in redacted
    assert report["regex_replacements"] == 0
