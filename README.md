# University AI Student Support — Stage 1

RAG-based AI chatbot that answers student queries from official university documents.

> 🤖 **AI Agents & New Contributors:** Read [`AGENTS.md`](AGENTS.md) before making any changes.
> 📖 **Full project context & decisions:** [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md)

---

## ⚡ Architecture: Agentic Dual-Path Step-Back RAG

UniAssist AI uses an **Agentic Dual-Path RAG Architecture** powered by Gemini Flash:
1. **Natural Dialogue & Pronoun Resolution**: Gemini reads multi-turn conversation history and resolves pronouns (*"these things"*, *"without winning"*) natively before issuing searches.
2. **Layout-Aware PDF Ingestion**: `pymupdf4llm` preserves structured Markdown tables (`| Category | Conditions | Benefit |`), guaranteeing numeric slabs and eligibility matrices are read without hallucinations.
3. **Dual-Path Step-Back Retrieval**: Generalizes student situations into abstract governing institutional categories, running dense semantic vectors and sparse BM25 keyword searches across both literal and step-back queries merged via **Multi-List Reciprocal Rank Fusion (RRF)**.
4. **Calibrated Cross-Encoder Reranking**: Re-ranks candidates with `cross-encoder/ms-marco-MiniLM-L-6-v2` using calibrated sigmoid confidence scoring.
5. **Universal Boundary & Eligibility Reasoning**: Evaluates student achievements against qualification thresholds (e.g. podium finishes vs participation) and explains ineligibility with citations.
6. **Academic Safety Guardrails**: Pre-flight filters intercept attendance bypass schemes, proxy requests, and prompt injection attacks.
7. **Query Analytics & Knowledge Gap Telemetry**: JSONL telemetry records response latencies and surfaces missing policies via `GET /api/admin/analytics`.
8. **Offline Fast Boot**: `HF_HUB_OFFLINE=1` loads Sentence-Transformers & Cross-Encoder directly from local cache with zero external network lag.


## Quick Start

### 1. Set up Python environment
```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

### 2. Configure API key
```bash
copy .env.example .env
# Open .env and add your GEMINI_API_KEY
# Get free key: https://aistudio.google.com/app/apikey
```

### 3. Add university documents
Place your university documents in the `documents/` folder:
```
documents/
├── academic/        ← attendance rules, CGPA, course registration
├── hostel/          ← hostel policies, room rules
├── fees/            ← fee structure, payment deadlines
├── examination/     ← exam rules, result policy, reappear
├── scholarships/    ← scholarship eligibility, process
└── general/         ← any other university docs
```
Supported: PDF, DOCX, XLSX, PPTX, HTML, TXT (including scanned PDFs via OCR)

### 4. Ingest documents
```bash
python -m ingestion.embedder --folder documents/
```

### 5. Start the server
```bash
python run.py
```

Open **http://127.0.0.1:8000** in your browser.

---

## Commands

| Command | Purpose |
|---|---|
| `python -m ingestion.embedder --folder documents/` | Ingest all docs |
| `python -m ingestion.embedder --file documents/hostel/policy.pdf` | Ingest single file |
| `python -m ingestion.embedder --folder documents/ --reset --yes` | Clear DB & re-ingest |
| `python run.py` | Start API + serve UI |
| `python evaluation/eval.py` | Run accuracy evaluation |
| `python evaluation/eval.py --verbose --save` | Eval with full output + save |

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | UniAssist Web Chat UI |
| POST | `/api/chat` | Send a message (JSON response) |
| POST | `/api/chat/stream` | Send a message (Server-Sent Events streaming) |
| DELETE | `/api/session/{id}` | Clear session memory |
| POST | `/api/ingest` | Trigger document ingestion (Admin) |
| DELETE | `/api/ingest/document/{file_name}` | Delete document chunks (Admin) |
| GET | `/api/admin/analytics` | Query latency & Knowledge Gap telemetry (Admin) |
| GET | `/api/stats` | Vector DB statistics |
| GET | `/api/health` | Health check |
| GET | `/docs` | Swagger API docs |

## Project Structure
```
RMS Rag Based/
├── documents/          ← Put university docs here
├── ingestion/          ← Document loading (pymupdf4llm), chunking, embedding pipeline
├── rag/                ← Dual-path retriever, calibrated reranker, LLM engine
├── api/                ← FastAPI backend, telemetry & routes
├── frontend/           ← Web chat UI (HTML + CSS + JS)
├── evaluation/         ← Test questions + accuracy evaluation
├── vector_store/       ← ChromaDB data (auto-created)
├── logs/               ← Query analytics & knowledge gap telemetry
├── config.py           ← All settings
├── run.py              ← Start server
└── requirements.txt
```
