"""
Policy Retriever Service
------------------------
Chunks a health-policy PDF, embeds chunks using Gemini's embedding API,
stores them in SQLite, and retrieves the top-k most relevant chunks for a query.
"""
from __future__ import annotations

import io

import numpy as np
import pdfplumber
from google import genai
from google.genai import types
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import PolicyChunk

_client = genai.Client(api_key=settings.gemini_api_key)

_CHUNK_SIZE = 400       # characters
_CHUNK_OVERLAP = 60     # characters
_TOP_K = 3


# ── Chunking ──────────────────────────────────────────────────────────────────

def _chunk_text(text: str) -> list[str]:
    chunks, start = [], 0
    while start < len(text):
        end = min(start + _CHUNK_SIZE, len(text))
        chunks.append(text[start:end].strip())
        start += _CHUNK_SIZE - _CHUNK_OVERLAP
    return [c for c in chunks if c]


# ── Embedding ─────────────────────────────────────────────────────────────────

def _embed_batch(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    embeddings: list[list[float]] = []
    # Batch in groups of 50 to stay well within API batch limits
    for i in range(0, len(texts), 50):
        batch = texts[i : i + 50]
        result = _client.models.embed_content(
            model=settings.gemini_embedding_model,
            contents=batch,
            config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
        )
        embeddings.extend([e.values for e in result.embeddings])
    return embeddings


def _embed_query(text: str) -> list[float]:
    result = _client.models.embed_content(
        model=settings.gemini_embedding_model,
        contents=text,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY"),
    )
    return result.embeddings[0].values


# ── Cosine similarity ─────────────────────────────────────────────────────────

def _cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(np.dot(va, vb) / denom) if denom > 0 else 0.0


# ── Public API ────────────────────────────────────────────────────────────────

def seed_policy(pdf_bytes: bytes, policy_filename: str, db: Session) -> int:
    """
    Parse a policy PDF, embed its chunks, and upsert into DB.
    Returns the number of chunks stored.
    """
    db.query(PolicyChunk).filter(PolicyChunk.policy_filename == policy_filename).delete()

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        full_text = "\n".join(page.extract_text() or "" for page in pdf.pages)

    chunks = _chunk_text(full_text)
    embeddings = _embed_batch(chunks)

    for idx, (chunk, emb) in enumerate(zip(chunks, embeddings)):
        db.add(PolicyChunk(
            policy_filename=policy_filename,
            chunk_index=idx,
            chunk_text=chunk,
            embedding=emb,
        ))

    db.commit()
    return len(chunks)


def retrieve_top_chunks(query: str, policy_filename: str, db: Session) -> list[str]:
    """Return the top-k policy chunks most relevant to the query string."""
    all_chunks: list[PolicyChunk] = (
        db.query(PolicyChunk)
        .filter(PolicyChunk.policy_filename == policy_filename)
        .all()
    )
    if not all_chunks:
        return []

    q_emb = _embed_query(query)
    scored = [
        (chunk.chunk_text, _cosine(q_emb, chunk.embedding))
        for chunk in all_chunks
    ]
    scored.sort(key=lambda x: x[1], reverse=True)
    return [text for text, _ in scored[:_TOP_K]]
