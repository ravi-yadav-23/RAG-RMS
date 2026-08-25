# AGENTS.md — AI Agent Instructions for This Repository

> **READ THIS FIRST** before making any changes to this codebase.
> This file exists to preserve decisions made by the development team.
> Do NOT override these decisions with your own preferences.

---

## What This Project Is

An **AI-powered student support chatbot** for a university (~10,000 students).
It is a **first-level support layer** — it answers student queries using official
university documents and database, NOT a replacement for RMS (the university's
existing request management system).

**Owner:** Ravi Dahiya | **Email:** ravidahiya9350@gmail.com
**Workspace:** `c:\MY Coding\RMS Rag Based`

---

## Current Stage: STAGE 1 (In Progress)

```
STAGE 1 (current):  AI chatbot — answers from university documents & policies (UniAssist AI)
HANDOVER ITEM:      Student SSO / Auth & Student Database connection (delegated to University IT)
STAGE 2 (future):   RMS integration — auto-create/route RMS tickets
```

**Do NOT implement Stage 2 features** (automatic RMS ticket creation, category
routing, faculty assignment) until explicitly instructed. Stage 1 RAG foundation must be
proven reliable first. Note that live student SSO/DB connection is handled directly by
University IT during project handover.

---

## Locked Technical Decisions

These decisions were made deliberately. Do NOT change them without explicit user approval.

| Decision | What | Why |
|---|---|---|
| **Architecture** | **Agentic Tool-Calling RAG** (`search_university_documents`) | Gemini natively resolves conversational pronouns ("these things", "without winning") across multi-turn history. Skips DB searches on chitchat/greetings. |
| **LLM** | Gemini Flash-Lite / Flash (`gemini-3.5-flash-lite`) | Cost & Quota: 10k students × 5q/day = 50k queries/day. Free/Production tier reliability without experimental 20 RPD caps. |
| **Vector DB** | ChromaDB (local, no server) | Free, simple, no infrastructure. Sufficient for Stage 1. |
| **Ingestion** | **Layout-Aware Parsing** (`pymupdf4llm`) | Preserves structured Markdown tables (`\| Col \|`). University policies have complex eligibility grids; flattening text causes row/column hallucinations. |
| **Chunking** | **Contextual Prepending + Sentence Boundary** | Prepends `[Document: <name> \| Category: <cat>]` to every chunk so dense retrieval retains global document context. Sentence-boundary prevents broken clauses. |
| **Retrieval Tool** | **Dual-Path Step-Back Hybrid Search + Multi-List RRF** | Combines literal queries + abstract step-back queries across BM25 and Semantic search, merged via Multi-List RRF. Catches exact keywords and governing policy concepts. |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Cross-encoder scores query + chunk together. Evaluates max logit across specific and step-back representations. |
| **Confidence** | **Calibrated Sigmoid Score** ($\ge 0.80$ = High) | Maps `ms-marco` raw logits smoothly to $[0, 1]$. Score gap is evaluated for borderline matches (0.45–0.80). |
| **Boundary Reasoning** | **Grounded Policy Ineligibility Evaluation** | When a student's achievement falls outside policy thresholds (e.g. top 1500 vs top 3 required), AI reasons through the rule and explains ineligibility with citations. |
| **Guardrails** | **Pre-flight Academic Integrity Filter** | Intercepts attendance bypass, proxy schemes, exam leaks, and prompt injections before calling LLM tools. |
| **Telemetry** | **Query Analytics & Knowledge Gap Logger** | Anonymized JSONL telemetry (`logs/query_analytics.jsonl`) tracks response times, escalations, and ungrounded queries for university admins (`GET /api/admin/analytics`). |
| **System prompt** | `system_instruction=` in `GenerativeModel()` | NOT in user message turn. Injecting system prompt into user message = prompt injection vulnerability. |
| **Offline HF** | `HF_HUB_OFFLINE=1` & `TRANSFORMERS_OFFLINE=1` | Embedding and Cross-Encoder load 100% offline from local cache, preventing HuggingFace network timeout delays. |
| **Async** | `asyncio.to_thread(ask, ...)` in chat endpoint | RAG pipeline is CPU-bound. Calling it synchronously blocks the entire event loop. |
| **Session cleanup** | Background `asyncio.create_task` every 30 min | Sessions accumulate forever without cleanup. The task runs in `lifespan`. |
| **File hashing** | SHA-256 (not MD5) | MD5 is cryptographically broken. |
| **Auth** | `X-Admin-Key` header with `hmac.compare_digest` | Constant-time comparison prevents timing attacks. |
| **Path traversal** | `_safe_resolve()` in ingest route | Confines document access to `DOCUMENTS_ROOT`. |


---

## What Each Key File Does

```
rag/
  query_processor.py   Normalization, Hinglish mapping, and Step-Back Query Abstraction
  bm25_index.py        In-memory BM25 keyword index (thread-safe, lazy-build)
  retriever.py         Dual-path hybrid search: BM25 + semantic → Multi-List RRF merge
  reranker.py          Cross-encoder reranking + calibrated sigmoid confidence assessment
  context_builder.py   Holds SYSTEM_PROMPT with boundary reasoning & safety guardrails
  llm.py               Agentic RAG engine: Gemini with native search_university_documents tool
ingestion/
  loader.py            Layout-aware PDF loading (pymupdf4llm) + DOCX/XLSX/PPTX/HTML/TXT
  chunker.py           Sentence-boundary chunking with contextual header prepending
  embedder.py          Sentence-transformers embedding + ChromaDB storage
  ocr.py               OCR for scanned PDFs (per-page, not range-based)
api/
  auth.py              X-Admin-Key middleware
  analytics.py         Query telemetry, response latency, and knowledge gap logger
  main.py              FastAPI app + lifespan (session cleanup background task)
  models.py            Pydantic models (ChatRequest, ChatResponse with sources field)
  routes/chat.py       POST /api/chat & /api/chat/stream — uses asyncio.to_thread
  routes/ingest.py     POST /api/ingest & GET /api/admin/analytics
  session.py           In-memory session store
evaluation/
  eval.py              Full evaluation harness (per-category, 5 metrics)
  test_questions.json  32 questions across 6 categories + adversarial/Hinglish cases
```

---

## The ChatResponse Shape (Do NOT remove these fields)

```python
class ChatResponse(BaseModel):
    session_id:    str
    answer:        str
    confidence:    Literal["high", "medium", "low"]
    escalate:      bool   # True for low AND medium confidence
    escalate_soft: bool   # True only for medium (answer was given, verify it)
    sources:       list[str]  # Parsed from LLM's **Sources:** block
```

---

## What NEVER to Do

- ❌ Do NOT inject system prompt into the user message turn
- ❌ Do NOT remove the `query_processor` step before retrieval
- ❌ Do NOT switch to pure semantic (embedding-only) retrieval — it breaks exact matches
- ❌ Do NOT set `reload=True` in `uvicorn.run()` unconditionally — it breaks lifespan tasks
- ❌ Do NOT use MD5 for file hashing
- ❌ Do NOT implement RMS ticket creation/routing (Stage 2, not yet)
- ❌ Do NOT answer student queries from LLM general knowledge — only from retrieved docs/DB
- ❌ Do NOT remove citation extraction (`sources` field) from the response

---

## Detailed Context

See [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md) for:
- Full project vision and ChatGPT conversation summary
- Problem statements and why we solve them this way
- Stage 1 vs Stage 2 detailed roadmap
- Cost analysis and model selection rationale
- Current implementation status of all 7 improvement phases
