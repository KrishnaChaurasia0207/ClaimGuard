"""
Integration tests for the /audit endpoint using FastAPI TestClient.
LLM calls are mocked so tests run offline without a real API key.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)

MOCK_LINE_ITEMS = [
    {"description": "Consultation", "amount": 500.0, "quantity": 1,
     "cpt_code": None, "category": "Procedure", "confidence_note": None},
    {"description": "Surgical Gloves", "amount": 150.0, "quantity": 2,
     "cpt_code": None, "category": "Consumable", "confidence_note": None},
]

MOCK_VERDICT_COVERED = {
    "index": 0, "verdict": "covered", "reason": "Consultation is covered under OPD.",
    "policy_excerpt": "OPD consultations are reimbursable.", "confidence": 0.92
}
MOCK_VERDICT_EXCLUDED = {
    "index": 1, "verdict": "excluded", "reason": "Gloves are non-payable consumables.",
    "policy_excerpt": "Consumables including gloves are excluded.", "confidence": 0.95
}


@pytest.fixture()
def sample_pdf_bytes():
    """Minimal valid PDF bytes for testing."""
    return (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj "
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj "
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f\ntrailer<</Size 4/Root 1 0 R>>\nstartxref\n9\n%%EOF"
    )


@patch("backend.services.policy_retriever.seed_policy", return_value=5)
@patch("backend.services.policy_retriever.retrieve_top_chunks", return_value=["Policy excerpt text."])
@patch("backend.services.bill_extractor._client")
@patch("backend.services.coverage_analyzer._client")
@patch("backend.utils.pdf_parser.pdf_has_extractable_text", return_value=True)
@patch("backend.utils.pdf_parser.extract_text_from_pdf", return_value="Consultation 500\nGloves 150")
def test_audit_endpoint_success(
    mock_extract, mock_has_text,
    mock_cov_client, mock_bill_client,
    mock_retrieve, mock_seed,
    sample_pdf_bytes,
):
    # Mock bill extractor LLM response
    mock_bill_resp = MagicMock()
    mock_bill_resp.text = json.dumps(MOCK_LINE_ITEMS)
    mock_bill_client.models.generate_content.return_value = mock_bill_resp

    # Mock batched coverage analyzer response
    mock_cov_resp = MagicMock()
    mock_cov_resp.text = json.dumps([MOCK_VERDICT_COVERED, MOCK_VERDICT_EXCLUDED])
    mock_cov_client.models.generate_content.return_value = mock_cov_resp

    response = client.post(
        "/audit",
        files={
            "bill_file": ("bill.pdf", sample_pdf_bytes, "application/pdf"),
            "policy_file": ("policy.pdf", sample_pdf_bytes, "application/pdf"),
        },
        data={"session_id": "test-session-123"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert "audit_id" in body
    assert len(body["line_items"]) == 2
    assert body["total_billed"] == 800.0
    assert body["coverage"][0]["verdict"] == "covered"
    assert body["coverage"][1]["verdict"] == "excluded"


def test_health_endpoint():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
