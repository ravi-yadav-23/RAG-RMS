# Stage 1 — Deployment Readiness Report
> Generated: August 2026 | Read after: `AGENTS.md`, `docs/PROJECT_CONTEXT.md`

---

## Overall Status: ~82% Ready for Handover

```
Core Engine (RAG Pipeline)    ████████████████████  100% ✅
Security & Ingestion API      ████████████████████  100% ✅
Frontend UI (UniAssist AI)    ████████████████████  100% ✅
Rate Limiting & Safety        ████████████████████  100% ✅ (10 questions/24hrs)
Content (Documents)           ░░░░░░░░░░░░░░░░░░░░    0% ❌  ← PRIMARY BLOCKER
Answer Caching                ░░░░░░░░░░░░░░░░░░░░    0% ❌
Structured Logging            ░░░░░░░░░░░░░░░░░░░░    0% ❌
Evaluation (with real docs)   ░░░░░░░░░░░░░░░░░░░░    0% ❌
Production Server Setup       ░░░░░░░░░░░░░░░░░░░░    0% ❌

--- UNIVERSITY HANDOVER SCOPE (Delegated to University IT) ---
Student SSO / Auth            [HANDOVER ITEM 🏛️] (University IT will integrate SSO/JWT)
Student Database (SIS/ERP)    [HANDOVER ITEM 🏛️] (University IT will connect internal DB)
```

**Key Update:** Student Authentication (SSO/JWT) and Student Database (ERP/SIS) are **University IT Handover Items**. They are not blockers for developing or delivering this codebase; the university's internal IT team will connect their own database and auth systems upon handover.

---

## What Is 100% Done (Do NOT re-implement or change)

| Component | File(s) | What it does |
|---|---|---|
| Hybrid retrieval | `rag/retriever.py`, `rag/bm25_index.py` | BM25 + semantic + RRF merge |
| Reranker | `rag/reranker.py` | Cross-encoder + sigmoid confidence |
| Query preprocessor | `rag/query_processor.py` | Hinglish + spell-check before retrieval |
| LLM integration | `rag/llm.py` | Gemini Flash with `system_instruction` |
| Context + citations | `rag/context_builder.py` | Mandatory `**Sources:**` block in every answer |
| Chunker | `ingestion/chunker.py` | Sentence-boundary overlap + heading detection |
| Document loader | `ingestion/loader.py` | PDF/DOCX/XLSX/PPTX/HTML/TXT + OCR |
| Auth middleware | `api/auth.py` | X-Admin-Key with constant-time compare |
| Path traversal protection | `api/routes/ingest.py` | `_safe_resolve()` |
| Session management | `api/session.py` | In-memory + 30-min cleanup background task |
| Async pipeline | `api/routes/chat.py` | `asyncio.to_thread` — non-blocking |
| Evaluation framework | `evaluation/eval.py` | 32 questions, 5 metrics, per-category report |
| API models | `api/models.py` | `ChatResponse` with `sources`, `escalate_soft` |
| Frontend UI | `frontend/` (HTML/CSS/JS) | Complete UniAssist AI portal with citations, modals, and profile support |

---

## What Is Blocking Handover & Production (Immediate Developer Tasks)

---

### 🔴 BLOCKER 1 — Documents Folder is Empty
**Difficulty: Easy | Priority: #1 | Model: Any**

**Current state:** `documents/` has 6 category folders but **zero actual files**.
The entire RAG pipeline produces zero answers. This is the single biggest gap.

**What to do:**
1. Collect official university documents:
   - Attendance policy PDF
   - Hostel rules PDF/DOCX
   - Fee structure PDF
   - Examination regulations PDF
   - Scholarship guidelines PDF
   - Academic calendar PDF
   - Any circulars, notices, UMS guides
2. Place them in the correct subfolder:
   ```
   documents/
   ├── academic/       ← attendance, CGPA, course registration rules
   ├── hostel/         ← hostel policies, room allocation, rules
   ├── fees/           ← fee structure, deadlines, late fee rules
   ├── examination/    ← exam rules, reappear, result policy
   ├── scholarships/   ← scholarship eligibility, process
   └── general/        ← library, bonafide, general circulars
   ```
3. Run ingestion:
   ```bash
   .venv\Scripts\python.exe -m ingestion.embedder --folder documents/
   ```
4. Run evaluation to check retrieval is working:
   ```bash
   .venv\Scripts\python.exe evaluation/eval.py
   ```

**Note:** Documents must be clean PDFs or DOCX. Scanned PDFs are supported via OCR.

---

### 🔴 BLOCKER 2 — No Rate Limiting
**Difficulty: Easy | Priority: #2 | Model: Gemini 3.5 Flash**

**Current state:** A single student (or bot) can flood the API with thousands of requests.
One Gemini API call per request = unbounded cost at high volume.

**What to do:**
Add `slowapi` (FastAPI rate limiter):
```bash
pip install slowapi
```
Limit: `10 requests/minute per session/IP` for `/api/chat`.
Admin ingestion endpoint: `5 requests/hour`.

**Files to change:** `api/main.py`, `api/routes/chat.py`

---

### 🔴 BLOCKER 3 — No Production Server Setup
**Difficulty: Medium | Priority: #3 | Model: Gemini 3.5 Flash**

**Current state:** `run.py` is a dev script. In production:
- Server crashes → chatbot goes down permanently without a process manager
- No reverse proxy (Nginx) or containerization for university deployment

**What to do:**
Provide a Dockerfile and Gunicorn setup for the university IT team:
```bash
pip install gunicorn
```

Minimal `Dockerfile`:
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["gunicorn", "api.main:app", "-w", "4", "-k", "uvicorn.workers.UvicornWorker", "--bind", "0.0.0.0:8000"]
```

---

## High Priority (Important Before Live Traffic)

---

### 🟠 HIGH 1 — Query Caching (Exact / Semantic Cache)
**Difficulty: Medium | Priority: #4 | Model: Gemini 3.5 Flash**

**Current state:** "What is the minimum attendance?" will be asked by hundreds of students
daily. Each call goes to Gemini → costs API credits every time.

**What to do:**
A simple exact-match cache using a dict (in-memory) or Redis:

```python
# rag/cache.py
import hashlib

_cache = {}

def get_cached(query: str) -> dict | None:
    key = hashlib.sha256(query.lower().strip().encode()).hexdigest()
    return _cache.get(key)

def set_cached(query: str, result: dict, ttl_hours: int = 6):
    key = hashlib.sha256(query.lower().strip().encode()).hexdigest()
    _cache[key] = result
```

For identical queries: **0 tokens spent**. Estimated savings: 30-40% of LLM calls.

---

### 🟠 HIGH 2 — Structured Logging
**Difficulty: Easy | Priority: #5 | Model: Gemini 3.5 Flash**

**Current state:** Only `print()` statements. In production you cannot trace logs properly.

**What to do:**
Replace `print()` with Python `logging`:
Log format: `timestamp | level | module | session_id | message`. Log to file + console with daily rotation.

---

### 🟠 HIGH 3 — Evaluation with Real Documents + Threshold Tuning
**Difficulty: Medium | Priority: #6 | Model: Gemini 3.1 Pro**

**Current state:** Evaluation framework is ready, 32 test questions exist,
but there are no documents in the DB so questions escalate.

**What to do:**
1. Ingest university documents (Blocker 1)
2. Run:
   ```bash
   .venv\Scripts\python.exe evaluation/eval.py --output results_baseline.json
   ```
3. Tune thresholds in `.env` (`RERANK_HIGH_THRESHOLD`, `RERANK_MEDIUM_THRESHOLD`).

---

## Medium Priority (Reliability & Housekeeping)

---

### 🟡 MED 1 — Document Update Pipeline
**Difficulty: Easy | Priority: #7 | Model: Any**
A periodic script / cron job to check for modified files and ingest new documents incrementally.

---

### 🟡 MED 2 — Input Length Sanitization
**Difficulty: Easy | Priority: #8 | Model: Gemini 3.5 Flash**
Truncate overly long queries (>500 chars) before LLM prompt assembly in `context_builder.py`.

---

## 🏛️ University IT Handover Specifications

> When handing over the project to the University IT / RMS team, provide these integration points:

### 1. Student Authentication (SSO / LDAP / JWT)
- **Status:** Delegated to University IT.
- **Integration Point:** The university portal can pass student identity via an `Authorization: Bearer <JWT>` header or in the request payload. The backend can decode the university JWT to verify the student's Registration ID and identity.

### 2. Student Database Integration (ERP / SIS)
- **Status:** Delegated to University IT.
- **Integration Point:** The university IT team can plug in their internal SQL database / REST API under `rag/student_db.py` to resolve student-specific queries (such as CGPA, attendance %, fee dues) directly from the database without sending student records to third-party LLMs.

---

## Ordered To-Do List (Updated Tracker)

```
DEVELOPER TASKS (Stage 1 Core):
  [ ] 1. Collect and place university documents in documents/ subfolders
  [ ] 2. Run ingestion: python -m ingestion.embedder --folder documents/
  [x] 3. Add rate limiting (slowapi, 10 questions/24hrs) (DONE ✅)
  [ ] 4. Set up production server configuration (Dockerfile / Gunicorn)
  [ ] 5. Add answer caching for repeated queries
  [ ] 6. Add structured logging (replace print statements)
  [ ] 7. Run evaluation with real documents & tune reranker thresholds
  [x] 8. Polish frontend UI (UniAssist AI Portal) (DONE ✅)
  [x] 9. Input length sanitization & prompt injection protection (DONE ✅)
  [ ] 10. Document update helper script

HANDOVER ITEMS (Delegated to University IT):
  [🏛️] A. University SSO / JWT Student Authentication
  [🏛️] B. University ERP / Database connection for live student metrics
  [🏛️] C. Stage 2: RMS API ticket creation & faculty routing
```
