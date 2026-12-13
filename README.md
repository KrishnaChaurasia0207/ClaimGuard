# ClaimGuard 🏥

> **AI Medical Bill Auditor & Policy Verifier**  
> Extracts itemised costs from a hospital bill, checks each line against your insurance policy, and flags excluded charges, sub-limit breaches, and low-confidence items for human review.

---

## Stack

| Layer | Technology |
|---|---|
| LLM | Gemini Flash (multimodal extraction + coverage analysis) |
| Embeddings | Gemini `text-embedding-004` (policy RAG) |
| Backend | FastAPI + SQLAlchemy + SQLite (swap-able to PostgreSQL) |
| Frontend | Streamlit |
| PII Redaction | Presidio + custom Indian-format regex |
| CI | GitHub Actions + pytest + ruff + mypy |

---

## Project Structure

```
ClaimGuard/
├── backend/
│   ├── main.py                   # FastAPI app + startup
│   ├── config.py                 # Env-var settings (pydantic-settings)
│   ├── database/
│   │   ├── models.py             # SQLAlchemy ORM (AuditRecord, PolicyChunk)
│   │   ├── schemas.py            # Pydantic request/response models
│   │   └── session.py            # DB engine + session factory
│   ├── routers/
│   │   ├── audit.py              # POST /audit — main triage pipeline
│   │   └── history.py            # GET /history
│   ├── services/
│   │   ├── pii_redactor.py       # Presidio + regex PII masking
│   │   ├── bill_extractor.py     # Gemini multimodal → LineItem[]
│   │   ├── policy_retriever.py   # PDF chunking + embedding + cosine retrieval
│   │   └── coverage_analyzer.py  # Gemini verdict + confidence threshold
│   ├── utils/
│   │   └── pdf_parser.py         # pdfplumber / PyMuPDF helpers
│   └── tests/
│       ├── test_pii_redactor.py
│       └── test_audit.py
├── frontend/
│   └── app.py                    # Streamlit single-page UI
├── data/                         # Sample bill & policy PDFs
├── .github/workflows/ci.yml
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

---

## Quickstart

### 1. Clone & install

```bash
git clone https://github.com/YOUR_USERNAME/ClaimGuard.git
cd ClaimGuard
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements-dev.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — add your GEMINI_API_KEY
```

### 3. Run backend

```bash
uvicorn backend.main:app --reload --port 8000
```

### 4. Run frontend (new terminal)

```bash
streamlit run frontend/app.py
```

Open **http://localhost:8501** in your browser.

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/audit` | Upload bill + policy → returns full audit JSON |
| `GET` | `/history?session_id=...` | List past audits for a session |
| `GET` | `/health` | Liveness probe |

### `POST /audit` — form-data fields

| Field | Type | Description |
|---|---|---|
| `bill_file` | file | Hospital bill (PDF / JPG / PNG) |
| `policy_file` | file | Insurance policy PDF |
| `session_id` | string (optional) | Client session identifier |

---

## How It Works

```
Bill (PDF/image)  ──┐
                    ▼
             [ PII Redactor ]  ← masks Aadhaar, PAN, phone, email
                    │
                    ▼
           [ Bill Extractor ]  ← Gemini Flash multimodal → LineItem[]
                    │
Policy PDF ─────►  [ Policy Retriever ]  ← chunk → embed → cosine search
                    │
                    ▼
         [ Coverage Analyzer ]  ← Gemini Flash → verdict + confidence
                    │
              confidence < 0.75?
                 yes ──► human_review flag
                 no  ──► covered / excluded / sub_limit
                    │
                    ▼
              [ SQLite DB ]  ← persisted AuditRecord
                    │
                    ▼
           Streamlit Dashboard
```

---

## Running Tests

```bash
pytest backend/tests/ -v --cov=backend --cov-report=term-missing
```

---

## Verdict Types

| Verdict | Meaning |
|---|---|
| ✅ `covered` | Item is reimbursable under the policy |
| ❌ `excluded` | Explicitly non-payable (consumables, registration fee, etc.) |
| ⚠️ `sub_limit` | Covered but billed amount exceeds policy cap |
| 🔍 `human_review` | LLM confidence too low — refer to insurer |

---

## Extending

- **Swap in PostgreSQL**: Change `DATABASE_URL` in `.env` — no code changes needed.
- **Add a vector DB**: Replace `policy_retriever.py`'s in-memory cosine search with ChromaDB or pgvector; the interface (`retrieve_top_chunks`) stays the same.
- **More PII types**: Add patterns to `_PATTERNS` in `pii_redactor.py`.
