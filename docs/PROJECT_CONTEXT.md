# Project Context — University AI Student Support System

> This document is the single source of truth for project decisions,
> architecture rationale, and current progress. Update it whenever a
> major decision is made or a phase is completed.
>
> **Last updated:** August 2026
> **Agent:** Read [`../AGENTS.md`](../AGENTS.md) first for quick rules.

---

## 1. Problem Statement

### Current university system (before this project)

Students with queries have two options:

```
Option A: Physical visit
  Student → Division of Student Relationship → Wait → Answer

Option B: RMS (Request Management System)
  Student → Open RMS → Select category → Select sub-category
          → Write query → Submit → Assigned to faculty
          → Faculty responds (could take hours or days)
```

**Problems with this:**
- Students must know which category/subcategory their query belongs to
- Wait time for even simple documentation questions (e.g. "What % attendance is required?")
- Faculty gets flooded with repetitive questions that are already answered in documents
- Students physically visiting is inefficient for both parties

### Proposed solution

Add an **AI first-level support layer** on top of the existing system:

```
Student → AI Chatbot → Instant answer from university docs
                     → If unknown → Guide to RMS (Stage 2: auto-create ticket)
                     → If personal data needed → Query student DB
```

**Key positioning:** This is NOT a replacement for RMS. RMS handles
official resolution, tracking, and accountability. This handles
instant information retrieval.

---

## 2. Project Owner & Access

- **Owner:** Ravi Dahiya | ravidahiya9350@gmail.com
- **Permission level:** Full — university databases, RMS, student records, all documentation
- **University size:** ~10,000 students
- **Expected load:** ~50,000 queries/day (10k students × 5 avg queries/day)

---

## 3. Phased Approach (Deliberate Decision)

### Why phases?

Building RAG + RMS integration simultaneously is risky. If the AI answers
are unreliable, the RMS auto-routing will make wrong tickets. The team
decided:

> **Stage 1 must be proven reliable before Stage 2 is built.**

### Stage 1 — AI Chatbot (CURRENT)

**Goal:** A highly accurate, citation-backed chatbot that answers
university queries from official documents and student DB.

```
Student Message + Full Conversation History
      ↓
Gemini 3.5 Flash (Agentic Tool-Calling Model)
      ↓
[Autonomous Decision: Need documentation search?]
      ├── NO  (e.g., "hello", "thank you") → Instant polite response
      └── YES (e.g., policy queries, follow-up "can i get these without winning")
            ↓
      Calls: search_university_documents(query)
            ↓
      Hybrid Retrieval (BM25 keyword + ChromaDB Semantic embedding → RRF merge)
            ↓
      Cross-Encoder Reranker (ms-marco-MiniLM-L-6-v2)
            ↓
      Confidence Assessment (sigmoid calibrated score: >= 0.80 = high)
            ↓
      Formatted Document Excerpts returned to Gemini
            ↓
Gemini synthesizes answer adhering strictly to context + mandatory **Sources:** block
      ↓
ChatResponse {session_id, answer, confidence, escalate, escalate_soft, sources}
```

#### Why Agentic Tool-Calling Architecture was Chosen:

1. **Native Coreference & Pronoun Resolution:**
   - In static pipeline RAG, the search engine searches every turn independently. If a student asks *"can i just get these things without winning"*, the database receives *"these things"*, which matches zero documents.
   - With Agentic Tool-Calling, Gemini reads the previous conversation turns, resolves *"these things"* to *"hackathon academic benefits (Duty Leave, Grade Upgradation, Course Equivalence)"*, and queries the database with the exact terms needed.

2. **Elimination of Brittle Heuristic Maps:**
   - Static abbreviation lookups (`_ABBREV_MAP`) cannot anticipate the endless slang, typos, and variations written by 10,000+ students.
   - Gemini handles acronym expansion (`SIH` → `Smart India Hackathon`, `ATKT` → `backlog/failed subject`), Hinglish phrasing, and typos natively when formulating the search tool query.

3. **Zero-Overhead Chitchat & Greetings:**
   - Greetings like *"hi"* or *"who are you"* do not trigger unnecessary vector database queries or waste server CPU cycles.

4. **Retains Full Hybrid & Reranking Power:**
   - Gemini does not perform search itself; it invokes `search_university_documents()`, which runs our proven **BM25 + Semantic ChromaDB + Cross-Encoder** pipeline behind the scenes.

5. **Sub-second Offline Embedding & Reranking:**
   - `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` ensure Sentence-Transformers and Cross-Encoder load directly from disk cache without hanging on external Hugging Face server checks.

**Scope of Stage 1 (Core Deliverable):**
- University policy documents (attendance, fees, hostel, examination, scholarships, academics)
- Fast, hybrid RAG engine (BM25 + Semantic + Cross-Encoder Reranker)
- Native conversational context resolution via Gemini Tool-Calling
- Citations & sources extraction
- Polished UniAssist AI web interface with live stats & RMS guide
- Three confidence levels: high → answer, medium → answer + soft escalate, low → hard escalate

**University Handover Scope (Delegated to University IT):**
- **Student Authentication (SSO / JWT):** The university IT team will hook their student login / portal auth into the API.
- **Student Database Connection (SIS / ERP):** The university IT team will wire their internal database connection for live student metrics (CGPA, fee ledger, live attendance).

**Out of scope for Stage 1:**
- Automatic RMS ticket creation
- Category/subcategory routing
- Faculty notification
- Ticket tracking

### Stage 2 — RMS Integration (FUTURE)

**Goal:** When the chatbot cannot answer (or student needs action, not info):

```
Intent Detection
      ↓
"This needs an RMS request"
      ↓
Category Detection → Finance → Scholarship → Payment Issue
      ↓
Confirmation: "Shall I raise this under Finance > Scholarship > Payment Issue?"
      ↓
Student confirms → RMS API → Ticket created → Faculty notified
```

**Why Stage 2 is hard:**
- Wrong category = ticket goes to wrong faculty
- Needs confidence + user confirmation before any RMS action
- RMS API integration must be carefully scoped

**Design principle:** Stage 1 is built so Stage 2 can be **plugged in** —
intent routing is already structured in the codebase as
`"information" | "student_data" | "action" | "unknown"`.

---

## 4. The Three Query Types

Every student query falls into one of three categories.
Each has a different data source:

| Query Type | Example | Source |
|---|---|---|
| **University policy** | "What is min attendance?" | RAG (university docs) |
| **Student-specific** | "What is my CGPA?" | University database |
| **Action/complaint** | "My scholarship wasn't credited" | RMS (Stage 2) |

The LLM is only used for types 1 and 2. Type 3 routes to RMS.
**Never use the LLM's general knowledge for university policy questions.**

---

## 5. Why These Technology Choices

### LLM: Gemini Flash

- **Cost:** 50,000 queries/day × ~730 tokens avg = ~36.5M tokens/day
- Gemini 2.5 Flash: ~$0.25/1M input tokens → ~$9.13/day → **~₹870/day**
- Much cheaper than GPT-4 class models at this volume
- `system_instruction` parameter supported natively (critical for security)

### Vector DB: ChromaDB

- Free, local, no server to manage
- Sufficient for Stage 1 (single-node university deployment)
- Can migrate to Pinecone/Weaviate for Stage 2 if scale demands it

### Retrieval: Hybrid BM25 + Semantic (NOT pure semantic)

**Why not pure semantic?**
Students ask things like:
- `"What is 75% attendance rule"` → semantic might miss exact `"75%"`
- `"Section 4.2 condonation"` → semantic embedding misses rule numbers
- `"Form No. 12B"` → semantic fails on form names

BM25 catches all exact keyword matches. Semantic catches meaning.
RRF (Reciprocal Rank Fusion) merges both without needing score normalization.

### Reranker: Cross-Encoder ms-marco-MiniLM-L-6-v2

- Bi-encoder (embedding) retrieval is fast but approximate
- Cross-encoder reads query + chunk together = much more accurate relevance
- ~90MB, runs locally, free
- Confidence assessed via `sigmoid(logit)` — NOT raw logit thresholds
  (raw thresholds like `> 2.0` are domain-specific guesses)

### Chunker: Sentence-boundary overlap + heading detection

- Word-boundary overlap breaks sentences → chunks start mid-sentence
  → embeddings are confused by incomplete sentences
- Heading detection: "4.2 Attendance Rules" separated from its content
  = retrieval finds the heading but not the rule

### Query Preprocessor (NEW in Phase 4)

Indian university context requires:
- Hinglish → English normalization (`"attendance short hai"` → `"attendance is shortage"`)
- Spell-check for university terms (`"attendence"` → `"attendance"`)
- Short query expansion using conversation history
- Runs BEFORE both BM25 and semantic retrieval

---

## 6. Security Decisions

| Threat | Mitigation |
|---|---|
| Unauthorized ingestion | `X-Admin-Key` header, `hmac.compare_digest` (constant-time) |
| Path traversal in ingest | `_safe_resolve()` confines to `DOCUMENTS_ROOT` |
| Prompt injection | `system_instruction=` in GenerativeModel, NOT in user message |
| Session ID injection | Regex validation: only `[A-Za-z0-9_-]` allowed |
| Timing attack on API key | `hmac.compare_digest` (not `==`) |
| Student A reading Student B's data | University DB queries always scoped to authenticated student ID |

---

## 7. Implementation Progress

### Completed Work (all verified passing)

| Phase | File(s) | Status |
|---|---|---|
| Security hardening | `api/auth.py`, `api/main.py`, `ingestion/`, `api/models.py` | ✅ Done |
| Phase 1: Chunker rewrite | `ingestion/chunker.py` | ✅ Done |
| Phase 2: Hybrid retrieval | `rag/bm25_index.py`, `rag/retriever.py`, `requirements.txt` | ✅ Done |
| Phase 3: Reranker calibration | `rag/reranker.py` | ✅ Done |
| Phase 4: LLM hardening + citations | `rag/query_processor.py`, `rag/llm.py`, `rag/context_builder.py`, `api/models.py` | ✅ Done |
| Phase 5: Async + session reliability | `api/routes/chat.py`, `api/main.py`, `run.py` | ✅ Done |
| Phase 6: Loader fixes | `ingestion/loader.py`, `ingestion/ocr.py` | ✅ Done |
| Phase 7: Evaluation overhaul | `evaluation/eval.py`, `evaluation/test_questions.json` | ✅ Done |

### Immediate Next Steps

1. **Add real university documents** to `/documents/` folder
   - Attendance policy, hostel rules, fee structure, examination guidelines
   - Format: PDF or DOCX (not .doc — legacy binary, unsupported)
   - Add metadata: document name, category, academic year
2. **Re-run evaluation** with real docs:
   ```
   .venv\Scripts\python.exe evaluation/eval.py --output results.json
   ```
3. **Tune reranker thresholds** based on real eval results
   - Adjust `RERANK_HIGH_THRESHOLD` in `.env` (currently 0.75)
4. **Student DB integration** — connect university DB for student-specific queries
5. **Load testing** — verify async pipeline handles concurrent students

---

## 8. Config Variables Reference

All in `.env` file (see `.env.example`):

```bash
# Core
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash-lite   # or gemini-2.0-flash

# Security
ADMIN_API_KEY=your_admin_key_here
ALLOWED_ORIGINS=http://localhost:3000,https://youruniversity.edu
DOCUMENTS_ROOT=./documents

# Retrieval
TOP_K_RETRIEVAL=8       # candidates before reranking
TOP_K_RERANK=3          # final chunks sent to LLM
BM25_TOP_K=20           # BM25 candidates before RRF merge

# Reranker confidence (sigmoid-normalized, 0–1)
RERANK_HIGH_THRESHOLD=0.75
RERANK_MEDIUM_THRESHOLD=0.45
RERANK_GAP_THRESHOLD=0.10

# Session
SESSION_TTL_MINUTES=60

# Server
API_HOST=127.0.0.1
API_PORT=8000
DEBUG=0   # set to 1 for dev (enables uvicorn reload)
```

---

## 9. API Endpoints Reference

```
POST /api/chat          Student sends a message → RAG pipeline → answer
POST /api/ingest        Admin: ingest documents into vector DB
DELETE /api/session/{id}  Clear conversation history for a session
GET  /api/health        Health check + DB stats
GET  /api/stats         Detailed DB statistics
```

**Chat request:**
```json
{"session_id": "student_abc123", "message": "What is minimum attendance?"}
```

**Chat response:**
```json
{
  "session_id": "student_abc123",
  "answer": "Students must maintain at least 75% attendance...\n\n**Sources:**\n• Attendance Policy 2026, Section 4.2",
  "confidence": "high",
  "escalate": false,
  "escalate_soft": false,
  "sources": ["Attendance Policy 2026, Section 4.2"]
}
```

---

## 10. Running the Project

```bash
# Start server (production)
.venv\Scripts\python.exe run.py

# Start server (development, with auto-reload)
$env:DEBUG="1"; .venv\Scripts\python.exe run.py

# Ingest documents
curl -X POST http://localhost:8000/api/ingest \
  -H "X-Admin-Key: your_key" \
  -H "Content-Type: application/json" \
  -d '{"folder": "./documents"}'

# Run evaluation
.venv\Scripts\python.exe evaluation/eval.py

# Run evaluation for one category
.venv\Scripts\python.exe evaluation/eval.py --category academic
```

---

## 11. Key Constraints to Remember

1. **University-only answers** — If information is not in retrieved docs, the system MUST escalate. Never answer from LLM general knowledge.
2. **Citations are mandatory** — Every answer must have a `**Sources:**` block. System prompt enforces this.
3. **Hinglish is normal** — Indian students write mixed Hindi-English. The query preprocessor handles this. Do not strip or ignore it.
4. **Stage 1 boundary** — No RMS ticket creation, no faculty assignment, no automatic escalation to RMS API.
5. **Cost sensitivity** — 50,000 queries/day. Every unnecessary token costs money. Keep RAG context compact (2-3 chunks, ~500 tokens each max).
6. **Async is required** — The chat endpoint MUST use `asyncio.to_thread`. The RAG pipeline (cross-encoder + LLM) takes 1-3 seconds. Synchronous calls block all other requests.
