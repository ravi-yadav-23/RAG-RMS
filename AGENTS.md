# AGENTS.md — AI Agent Instructions for This Repository

> **READ THIS FIRST** before making any changes to this codebase.
> This file exists to preserve decisions made by the development team.
> Do NOT override these decisions with your own preferences.

---

## What This Project Is

An **AI-powered student support assistant** for a university (~10,000 students).
It is a **first-level support layer** — it answers student queries using official
university documents and campus notices, NOT a replacement for RMS (the university's
existing request management system).

It has three student-facing parts and an admin portal:
- **RMS pre-filing assistant** (main flow): the student writes a subject + description;
  one Gemini call answers from the documents AND suggests the RMS department
  (category / sub-category / dealing official). The student confirms the department and
  gets a ready-to-file request to copy into RMS.
- **Chatbot** (UniAssist): multi-turn, agentic tool-calling RAG.
- **Campus notice board**: live notices; a banner warns while the student types if a
  notice already covers their issue ("ticket deflection").
- **Admin portal** (`/admin/`): documents, FAQs, notices (with engagement counts and a
  match tester), analytics and knowledge gaps.

**Owner:** Ravi Dahiya | **Email:** ravidahiya9350@gmail.com
**Workspace:** `c:\MY Coding\RMS Rag Based`

---

## Current Stage: STAGE 1 (Demo / Pilot)

```
STAGE 1 (current):  Answers from university documents + notices, and SUGGESTS the RMS
                    department. The request is prepared for the student, not filed.
HANDOVER ITEM:      Student SSO / Auth & Student Database connection (delegated to University IT)
STAGE 2 (future):   RMS integration — create/route RMS tickets automatically
```

**Do NOT implement Stage 2 features** (filing RMS tickets, assigning them to faculty,
generating RMS reference numbers) until explicitly instructed. The last step of the RMS
form is "Your RMS Request Is Ready to File — it has not been submitted yet" with Copy /
Open UMS buttons. Never show a fake "submitted" message or fake RMS number.

**Demo scope:** this code will be rewritten when integrated into the student portal.
Student identity, admin login, per-student rate limits and the real document set come
from the portal / University IT. Focus changes on the core AI, retrieval, classification
and notice logic.

**Expected load:** ~50k queries per **month** (not per day).

---

## Locked Technical Decisions

These decisions were made deliberately. Do NOT change them without explicit user approval.

| Decision | What | Why |
|---|---|---|
| **Architecture** | **Agentic Tool-Calling RAG** (`search_university_documents`) in the chatbot; single JSON-mode call (answer + category) in the RMS form | Gemini natively resolves conversational pronouns ("these things", "without winning") across multi-turn history. Skips DB searches on chitchat/greetings. |
| **LLM** | Gemini Flash-Lite (`gemini-3.5-flash-lite`) via `google-generativeai` 0.8.6 | Cost & quota at ~50k queries/month. The SDK is end-of-support; migrate to `google-genai` at portal integration. |
| **Gemini keys** | Key pool in `rag/gemini_keys.py` (`GEMINI_API_KEY` + `GEMINI_API_KEYS`, comma-separated) | Round-robin; a key that hits 429 rests and the same request retries on the next key; a rejected key rests 1 h. Each request uses its own client (never `genai.configure()`, which is global and races). Keys are never logged. |
| **Vector DB** | ChromaDB (local, no server), committed in `vector_store/` | Free, simple, no infrastructure. `vector_store/` is in `.gitignore` — commit it with `git add -f vector_store/` after re-ingesting. |
| **Ingestion** | **Layout-Aware Parsing** (`pymupdf4llm`) | Preserves structured Markdown tables (`\| Col \|`). University policies have complex eligibility grids; flattening text causes row/column hallucinations. |
| **Chunking** | **Token-sized chunks + Contextual Prepending + Sentence Boundary** (`CHUNK_MAX_TOKENS=240`, `CHUNK_OVERLAP_TOKENS=30`) | Sizes are counted with the embedding model's tokenizer, header included: `all-MiniLM-L6-v2` reads only 256 tokens, so larger chunks were silently truncated. Line breaks are kept; long tables are split by rows with the header row repeated in every piece. Every chunk starts with `[Document: <name> \| Category: <cat>]`. |
| **Document category** | The top-level folder under `documents/` (e.g. `documents/Placements/` → `placements`) | The admin panel treats folder name = category. Keyword guessing only for files outside `documents/`. |
| **Retrieval Tool** | **Dual-Path Step-Back Hybrid Search + Multi-List RRF** (`TOP_K_RETRIEVAL=12`, `TOP_K_RERANK=5`) | Combines literal queries + abstract step-back queries across BM25 and Semantic search, merged via Multi-List RRF. Catches exact keywords and governing policy concepts. |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Cross-encoder scores query + chunk together. Evaluates max logit across specific and step-back representations. |
| **Confidence** | **Calibrated Sigmoid Score** (≥ 0.80 = High, ≥ 0.45 = Medium, gap 0.10) | Calibrated with `evaluation/retrieval_eval.py` (real questions: median 0.997; topics with no document: median 0.25). **RMS form:** confidence = the lower of retrieval and Gemini's own rating; no valid source → low. **Chatbot:** confidence comes from the documents the answer actually cites; a cited campus notice counts as high; "not covered" answers are low. |
| **Citations** | Server-validated | RMS form: documents are numbered in the prompt, Gemini returns `sources: [n]`, the server writes the Sources line from real file names. Chatbot: only citations of documents retrieved in that turn (or notices shown in that turn) are kept and the Sources block is rewritten. Never fall back to "all retrieved documents". |
| **Relevance cut** | RMS form drops reranked chunks below the medium threshold | Weak chunks invite ungrounded answers. With none left, the prompt says "no document matched — do not answer from general knowledge". |
| **Boundary Reasoning** | **Grounded Policy Ineligibility Evaluation** | When a student's achievement falls outside policy thresholds (e.g. top 1500 vs top 3 required), AI reasons through the rule and explains ineligibility with citations. |
| **Guardrails** | **Pre-flight Academic Integrity Filter** (`check_guardrails` in `rag/context_builder.py`) — runs in BOTH the chatbot and the RMS form | Intercepts attendance bypass, proxy attendance (English + Hinglish), forged documents, paper leaks, record tampering and prompt injections before any LLM call. Deliberately does NOT block "change" requests (exam centre, name on grade card) or "proxy error" on Wi-Fi. In the RMS form a refusal still lets the student pick a category (they may be reporting someone else). Regression set: `evaluation/guardrail_test.json`. |
| **Platform names** | "PLATFORM NAMES" block in the RMS prompt (`rag/classifier.py`) | Students name the platform, not the office. NeoColab and Mercer Mettl are third-party platforms whose problems PEP handles (confirmed by the owner): NeoColab → PEP > Practice Platform > Login Credential Issue, Mercer Mettl → PEP > Assessment Test > Test interface issue; UMS / e-mail / Wi-Fi → IT. Add new platforms there (and a case in `evaluation/preflight_category_test.json`). |
| **Category mapping** | Exact (normalised) match against `data.json` only | When the AI's category doesn't match exactly one entry, the unmatched fields are left EMPTY with `needs_manual_selection: true` and the student chooses. Never default to the first category / sub-category. Errors never reach the student (server log only). |
| **RMS form output** | Gemini JSON mode with `response_schema`, `strict=False` parsing, one retry | Raw newlines in JSON used to break 10% of requests. |
| **Notice matching** | One matcher for the typing banner and the chatbot: `rag/notice_matcher.py` | Notices are shown **while the student types** (word matching, no AI cost), so a student whose issue is already announced can stop before any AI call. The RMS form's AI call does NOT receive notices and the answer page shows none. Whole-word concept lexicon (DL = duty leave, bus = shuttle …) + admin keywords; banner needs score ≥ 3, chatbot candidates ≥ 2. Safety reports (ragging, harassment, theft, emergencies) NEVER get a banner. Expired notices (IST, end of day) are hidden everywhere. |
| **Telemetry** | **Query Analytics & Knowledge Gap Logger** + notice engagement events (typing banner) | `logs/query_analytics.jsonl` stores the raw query text (chatbot: with the session id; RMS form: subject, description and suggested department — `type: rms_preflight`). NOT anonymised — review before a real pilot. Only chatbot and RMS-form events count as queries; `deflection_event` lines are outcomes. Cited sources are merged by file stem. `logs/notice_events.jsonl` stores anonymous shown / resolved / dismissed / filed_anyway events ("tickets prevented"). Dashboard: `GET /api/admin/analytics` (in `api/routes/admin.py`). |
| **System prompt** | `system_instruction=` in `GenerativeModel()` | NOT in user message turn. Injecting system prompt into user message = prompt injection vulnerability. |
| **Offline HF** | `HF_HUB_OFFLINE=1` & `TRANSFORMERS_OFFLINE=1` | Embedding and Cross-Encoder load 100% offline from local cache, preventing HuggingFace network timeout delays. The Dockerfile downloads both models at build time and then runs with both set to 1. Deployment: `docs/DEPLOY_HF_SPACE.md` (free Gradio Space: `app.py` + `deploy/hf-space/`) and `docs/DEPLOY.md` (needs ~1 GB RAM: Google Cloud Run or a VM, not Render's 512 MB plans; `.gcloudignore` keeps `vector_store/` in the upload). |
| **Async** | `asyncio.to_thread(ask, ...)` in chat endpoint | RAG pipeline is CPU-bound. Calling it synchronously blocks the entire event loop. |
| **Session cleanup** | Background `asyncio.create_task` every 30 min | Sessions accumulate forever without cleanup. The task runs in `lifespan`. |
| **File hashing** | SHA-256 (not MD5) | MD5 is cryptographically broken. |
| **Auth** | `X-Admin-Key` header with `hmac.compare_digest` | Constant-time comparison prevents timing attacks. (Demo only — replaced by portal admin login.) |
| **Path traversal** | `_safe_resolve()` in ingest route | Confines document access to `DOCUMENTS_ROOT`. |


---

## What Each Key File Does

```
rag/
  query_processor.py   Normalization, Hinglish mapping, and Step-Back Query Abstraction
  bm25_index.py        In-memory BM25 keyword index (thread-safe, lazy-build)
  retriever.py         Dual-path hybrid search: BM25 + semantic → Multi-List RRF merge
  reranker.py          Cross-encoder reranking + calibrated sigmoid confidence assessment
  context_builder.py   Chatbot SYSTEM_PROMPT + check_guardrails() (shared with the RMS form)
  llm.py               Chatbot: agentic Gemini with search_university_documents tool;
                       validates citations and labels confidence (_label_answer)
  classifier.py        RMS form: retrieval + one JSON-mode Gemini call (answer + RMS category),
                       numbered-document citations, exact taxonomy mapping, guardrail first
  notice_matcher.py    Shared notice matcher (typing banner / chatbot)
  gemini_keys.py       Gemini API key pool with rotation and failover
ingestion/
  loader.py            Layout-aware PDF loading (pymupdf4llm) + DOCX/XLSX/PPTX/HTML/TXT
  chunker.py           Token-sized chunking, table-aware, with contextual header prepending
  embedder.py          Sentence-transformers embedding + ChromaDB storage (CLI entry point)
  metadata.py          Chunk metadata; category = top-level folder under documents/
  ocr.py               OCR for scanned PDFs (per-page, not range-based)
api/
  auth.py              X-Admin-Key middleware
  analytics.py         Query telemetry, response latency, and knowledge gap logger
  notices.py           Notice storage, expiry (IST), seed notices, engagement events
  main.py              FastAPI app + lifespan (session cleanup background task)
  models.py            Pydantic models (ChatRequest, ChatResponse with sources field, notices)
  routes/chat.py       POST /api/chat & /api/chat/stream — uses asyncio.to_thread
  routes/classify.py   POST /api/rms/preflight (answer + RMS category + sources; no notices),
                       auto-resolve records, deflection logging, taxonomy
  routes/notices.py    Public notice board, POST /api/notices/match (typing banner),
                       POST /api/notices/{id}/events (engagement)
  routes/admin.py      Admin portal API incl. GET /api/admin/analytics (also RMS routing
                       accuracy: AI-suggested vs filed department), notice CRUD,
                       POST /api/admin/notices/test-match, POST /api/admin/test-query
                       (AI test console: passages + scores, answer, department; not logged)
  routes/ingest.py     POST /api/ingest, DELETE /api/ingest/document/{file_name}, GET /api/stats
  session.py           In-memory session store
frontend/
  app.js               Student React app (compiled in the browser by Babel-standalone)
  admin/index.html     Admin portal (vanilla JS)
data.json              RMS taxonomy: category types → master categories → categories →
                       sub-categories + dealing officials (updated from the live RMS export,
                       1 Dec 2026; SPR101/SPR102 and B.H-5 C kept from the older
                       list — the export was partial). After replacing it, run evaluation/preflight_eval.py and
                       fix any old names in rag/classifier.py routing examples and the test file.
                       A category may have no sub-categories (e.g. Visa / FRRO) — that is valid.
evaluation/
  retrieval_eval.py    Retrieval + confidence check (no Gemini) on retrieval_test.json
  guardrail_eval.py    Integrity-filter check (no Gemini) on guardrail_test.json
  preflight_eval.py    RMS routing check (uses Gemini) on preflight_category_test.json
  eval.py              Older end-to-end chatbot harness on test_questions.json (36 questions)
```

---

## Tests to Run After Changes

| Changed | Run | Expected today |
|---|---|---|
| Documents, chunking, embedder, reranker, thresholds | `python -m evaluation.retrieval_eval` | right document first 35/36; answer reaches Gemini 34/35; no-document topics mostly low |
| Guardrail patterns | `python -m evaluation.guardrail_eval` | 49/49 |
| RMS prompt, classifier, `data.json` | `python -m evaluation.preflight_eval --delay 1` | 39–40/40 full path (one case may vary between runs; re-run it alone to check) |

Re-ingest after changing documents or chunking:
`python -m ingestion.embedder --folder documents/ --reset -y`, then re-run the retrieval
check, re-check the thresholds, and commit with `git add -f vector_store/`.

---

## The ChatResponse Shape (Do NOT remove these fields)

```python
class ChatResponse(BaseModel):
    session_id:    str
    answer:        str
    confidence:    Literal["high", "medium", "low"]
    escalate:      bool   # True for low AND medium confidence
    escalate_soft: bool   # True only for medium (answer was given, verify it)
    sources:       list[str]  # From the LLM's Sources block, validated against this turn's retrieved documents / notices
```

---

## What NEVER to Do

- ❌ Do NOT inject system prompt into the user message turn
- ❌ Do NOT remove the `query_processor` step before retrieval
- ❌ Do NOT switch to pure semantic (embedding-only) retrieval — it breaks exact matches
- ❌ Do NOT set `reload=True` in `uvicorn.run()` unconditionally — it breaks lifespan tasks
- ❌ Do NOT use MD5 for file hashing
- ❌ Do NOT implement RMS ticket filing/assignment or show fake RMS numbers / "submitted" messages (Stage 2, not yet)
- ❌ Do NOT answer student queries from LLM general knowledge — only from retrieved docs, notices or DB
- ❌ Do NOT remove citation extraction (`sources` field) from the response, and do NOT fill it with documents the answer didn't cite
- ❌ Do NOT silently default to a category or sub-category the AI didn't clearly choose
- ❌ Do NOT show a notice banner for safety reports (ragging, harassment, theft, emergencies)
- ❌ Do NOT change chunking, embedding model or confidence thresholds without re-running `evaluation/retrieval_eval.py`
- ❌ Do NOT call `genai.configure()` per request or log API keys — use `rag/gemini_keys.py`

---

## Detailed Context

See [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md) for:
- Full project vision and ChatGPT conversation summary
- Problem statements and why we solve them this way
- Stage 1 vs Stage 2 detailed roadmap
- Cost analysis and model selection rationale
- Current implementation status of all 7 improvement phases

See [`CODE_REVIEW.md`](CODE_REVIEW.md) for the pre-pilot review (findings C1–M14) and
which items are still open. (It is a snapshot from 23 Nov 2026; many items are fixed.)
