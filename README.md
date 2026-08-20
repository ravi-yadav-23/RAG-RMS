# University AI Student Support — Stage 1

RAG-based AI chatbot that answers student queries from official university documents.

> 🤖 **AI Agents & New Contributors:** Read [`AGENTS.md`](AGENTS.md) before making any changes.
> 📖 **Full project context & decisions:** [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md)

---

## ⚡ Architecture: Agentic Tool-Calling RAG

UniAssist AI uses an **Agentic Tool-Calling Architecture** powered by Gemini Flash:
1. **Natural Dialogue & Context**: Gemini reads multi-turn conversation history and resolves pronouns (*"these things"*, *"without winning"*) natively before issuing searches.
2. **High-Precision Hybrid Search**: When documentation lookup is needed, Gemini invokes the `search_university_documents()` tool powered by **BM25 Keyword Search + Semantic ChromaDB Vector Search (RRF Merge)** + **Cross-Encoder Reranking (`ms-marco-MiniLM`)**.
3. **Mandatory Citations & Guardrails**: Every verified response ends with an extracted `**Sources:**` block. If official documents lack coverage, confidence scoring safely triggers RMS ticket guidance.
4. **Offline Fast Boot**: `HF_HUB_OFFLINE=1` loads Sentence-Transformers & Cross-Encoder directly from local cache with zero external network lag.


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
| `python -m ingestion.embedder --folder documents/ --reset` | Clear DB & re-ingest |
| `python run.py` | Start API + serve UI |
| `python evaluation/eval.py` | Run accuracy evaluation |
| `python evaluation/eval.py --verbose --save` | Eval with full output + save |

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | Chat UI |
| POST | `/api/chat` | Send a message |
| DELETE | `/api/session/{id}` | Clear session memory |
| POST | `/api/ingest` | Trigger document ingestion |
| GET | `/api/stats` | Vector DB statistics |
| GET | `/api/health` | Health check |
| GET | `/docs` | Swagger API docs |

## Project Structure
```
RMS Rag Based/
├── documents/          ← Put university docs here
├── ingestion/          ← Document loading, chunking, embedding pipeline
├── rag/                ← Retriever, reranker, LLM integration
├── api/                ← FastAPI backend + routes
├── frontend/           ← Web chat UI (HTML + CSS + JS)
├── evaluation/         ← Test questions + accuracy evaluation
├── vector_store/       ← ChromaDB data (auto-created)
├── config.py           ← All settings
├── run.py              ← Start server
└── requirements.txt
```
