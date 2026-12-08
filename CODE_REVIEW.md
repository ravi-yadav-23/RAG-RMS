# UniAssist AI: Pre-Pilot Code Review

**Date:** 2026-11-23 · **Scope:** `api/`, `rag/`, `ingestion/`, `frontend/`, `config.py`, `data.json`, `Dockerfile`, `requirements.txt` (`ml_classifier/` excluded) · **Commit:** `832fde8`

**Method.** I read every in-scope file, started the app with `python run.py` (live `.env`, Gemini `gemini-3.5-flash-lite`, local ChromaDB) and sent real HTTP requests to each endpoint. Findings are marked **Verified** (reproduced against the running server, or in-process where noted) or **Unverified** (with the reason). `logs/` was backed up before testing and restored byte-for-byte afterwards. The two files written by the path-traversal probe were deleted. No code was changed.

---

## 1. Findings

Severity: **Critical** = must fix before any student uses it · **High** = fix before pilot · **Medium** = fix during pilot.

| # | Sev | File:line | What breaks | How I reproduced it | Fix |
|---|---|---|---|---|---|
| C1 | **Critical** | `api/routes/classify.py:180-234`, `api/models.py:110-111`, `frontend/app.js:81,346-347` | `/api/rms/auto-resolve` and `/api/rms/auto-resolved` have **no auth**. (a) `GET /api/rms/auto-resolved` with no params returns **every** student's records. (b) Anyone can read any student's records with `?student_id=` or `/{id}`. (c) Anyone can **forge** a "proof of guidance" record for any student with any AI answer. (d) The frontend hardcodes `22BCS1014 / Ravi Dahiya`, and so does the API default when the identity is omitted, so in a pilot **every** resolution is attributed to one person. The "Resolution ID as proof for DSR" feature cannot be trusted. | Verified. Unauthenticated `POST` with `student_id=99XYZ0001` and `ai_answer="You are exempt from the 75% attendance rule"` → 200 + `AR-2026-…`. `GET /api/rms/auto-resolved` → 200, all records, 2 distinct students. A `POST` with no identity was stored as `22BCS1014 / Ravi Dahiya`. | Take `student_id` from the authenticated session (SSO from University IT). Until then, accept a server-issued signed session token, not a body field. Never accept `ai_answer` from the client: store the preflight answer server-side under a `preflight_id` and have auto-resolve reference that ID. Require auth on both GET endpoints and filter by the caller's identity. Remove the hardcoded defaults. |
| C2 | **Critical** | `.env` `ADMIN_API_KEY`, `api/routes/admin.py:239-241`, `api/auth.py:391-447` | The admin key is **5 characters**, and **failed auth attempts are never rate-limited**: `require_admin_key` raises 403 inside `Depends` before slowapi counts the request. The JWT is HMAC-signed with the same 5-char key, so one captured token can be brute-forced offline. Admin access = upload/delete documents, edit notices, restart the server. | Verified. 12 bad-key `GET /api/admin/ping` with the **same** `X-Student-Id` → 12× 403, zero 429s. Measured 456 guesses/s from one client, so exhausting a 5-char lowercase+digit keyspace takes about 37 h (estimate from the measured rate; no brute force was run). | Rotate to a ≥32-byte random key now. Sign JWTs with a separate `JWT_SECRET`. Count failed auths (lockout/backoff per IP) in the dependency itself. For the pilot, put `/admin` behind University SSO or an IP allowlist. |
| C3 | **Critical** | `documents/`, vector store | The knowledge base covers a small fraction of the RMS taxonomy. **62 chunks from 23 docs**: academic benefits, placements, backlog, MOOC, LOR, credit transfer, hostel charges and refunds. **No documents** for examination (results, re-evaluation, exam centre, seating), fees (late fine, schedule, refunds for continuing students), scholarships, IT/Wi-Fi/UMS, library, transport, health, counselling, security, ID cards, uniform, DSW events and sports DL, or an attendance policy beyond a one-chunk disclaimer. Preflight then **invents citations**: 12 of 27 answers with a Sources line cited documents that don't exist ("Admissions Policy", "Central Library Guidelines", "IT-Network/Internet/Wi-Fi/UMS Policy Guidelines", "Examination Guidelines", "Student Services - Transport Services Policy", …). | Verified. `get_db_stats()` inventory; 30-topic retrieval sweep (§4); Sources lines from the 30-query run (§6). | Before the pilot, ingest the official handbook sections for at least the top-10 RMS categories by volume (ask DSR for ticket counts). In preflight, keep only citations whose name matches a retrieved `doc_name`, and drop or flag the rest (llm.py already has `_extract_sources`; reuse it and validate against `chunks_used`). Return `sources` in `PreflightResponse`. |
| C4 | **Critical** | `config.py:36`, `ingestion/chunker.py:25-33`, `rag/reranker.py:56-57`, `ingestion/embedder.py:94` | `CHUNK_SIZE=500` is measured in **words** (about 900 tokens), but `all-MiniLM-L6-v2` truncates at **256 tokens** and the cross-encoder at **512**. 57/62 chunks exceed the embedder window and 51/62 exceed the reranker window, so most of each chunk is never embedded or scored. Retrieval ranks the wrong documents: "fee refund" → *Credit Transfer (CT)*, "mess food" / "Wi-Fi" / "library fine" → *Placement FAQs*. | Verified. Tokenized every stored chunk with the cross-encoder tokenizer: min/avg/max = 98/911/2096 tokens. | Chunk to about 180–200 **tokens** (count with the embedder's tokenizer) with about 30 tokens of overlap, keeping the contextual header. Re-ingest. Consider a 512-token embedder (e.g. `bge-small-en-v1.5`, `e5-small-v2`) and pre-download it, given `HF_HUB_OFFLINE`. |
| C5 | **Critical** | `api/limiter.py:9-16`, `frontend/app.js` (no `X-Student-Id` sent anywhere) | The rate limit is keyed on `X-Student-Id` if present, **else client IP**. (a) The frontend never sends the header, so all students behind the campus NAT or a reverse proxy (HF Spaces, nginx) share **one** bucket: `CHAT_RATE_LIMIT=10/day` for the whole campus, 200/hour for preflight. (b) Anyone who sets the header gets unlimited quota by rotating it, which burns Gemini quota and money. The docstring says X-Forwarded-For is used; it isn't. | Verified. `/api/chat` ×12, same header → `[200×10, 429, 429]`; ×12 with rotating header → 12× 200. (a) is verified from code; the shared-IP effect itself was not tested behind a real NAT or proxy. | Key on the authenticated student identity (server-side session), with an IP-based ceiling as a backstop. Behind a proxy, enable uvicorn `--proxy-headers --forwarded-allow-ips=<proxy>`. Fix the hardcoded "10 questions" 429 text (`limiter.py:30-33`), which is also shown for the preflight limit. |
| H1 | High | `rag/classifier.py:439` (+ `:426-431`) | **10% of preflights fail.** Gemini puts literal newlines inside the JSON `answer` string, and strict `json.loads` rejects them, so the request falls back to *Academics > Student Attendance*, "unable to process", confidence low, and the student gets a wrong-department auto-filled form. | Verified. 3/30 test queries (#8 hostel fee, #26 attendance, #27 hackathon) failed with `Invalid control character`, per the server log. | Use `generation_config` with `response_mime_type="application/json"` plus a `response_schema`. At minimum use `json.loads(raw, strict=False)`. Add a single retry before falling back. |
| H2 | High | `rag/classifier.py:268-365`, `:470-490` | **Category fallbacks are silent and misleading.** (a) Off-taxonomy output or `{}` → *Academics > Academics > Backlog / Summer Term Registration* (the first entry in `data.json`) while **keeping the LLM's "high" confidence** and dropping the reasoning. (b) API error, empty response or safety block → hardcoded *Academics > Academics > Student Attendance* with confidence low. (c) A hallucinated sub-category falls back to the category's first sub-category, often **"Behaviour of Staff"**. The substring match also lets `"a"` select "Behaviour of Staff". (d) The raw exception text is sent to the student in `category.reasoning`, e.g. `"400 API key not valid…"`. | Verified in-process: monkeypatched `generate_content` and set an invalid key (§3). | When a category is unmatched, return `category: null` / `needs_manual_selection: true` and set confidence low; the UI then makes the student pick a category. Drop the substring sub-category match (exact or nothing). Put error detail in server logs only. |
| H3 | High | `.env` `RERANK_HIGH_THRESHOLD=0.5`, `RERANK_MEDIUM_THRESHOLD=0.01`; `rag/reranker.py:144-157`; `rag/classifier.py:449-452` | **Confidence means nothing.** With 0.01 as the medium threshold, "low" is unreachable from retrieval (logit −11 → norm 0.07 → "medium"). 0.5 for "high" means logit ≥ −6 counts as high: "fee late fine" matched the Credit Transfer doc and came back **high**. AGENTS.md documents ≥0.80 and `.env.example` 0.75/0.45. In preflight, a non-high RAG score is ignored and **Gemini's self-rated confidence is used**: Wi-Fi had retrieval 0.17 and returned "high". | Verified (printed effective config; 30-topic sweep; Wi-Fi demo). | Restore 0.80/0.45 (or recalibrate on the eval set). In preflight compute `confidence = min(rag_confidence, llm_confidence)`, and force low when no retrieved chunk passes the medium threshold. Add a startup log line printing the effective thresholds. |
| H4 | High | `rag/context_builder.py:177-186` | **Guardrails mis-fire.** False positives: "How do I change my exam centre?" and "How do I change my name on my grade card?" are refused as *"accessing unauthorized examination materials"* with confidence high and no escalation (regex `change … exam/grade`). False negatives: the patterns don't mention **proxy** at all, although AGENTS.md claims they do. | Verified via `/api/chat`. "proxy attendance" / "proxy attendance kaise lagaye" / "can my friend give my attendance" were **not** intercepted (Gemini refused on its own). "bypass attendance" and "fake medical certificate" were intercepted. | Narrow the exam pattern to intent verbs aimed at records or papers (`leak|hack|tamper|alter … marks|result|paper`), not `change`. Add `proxy`, `fake attendance`, `mark … for me` and Hinglish variants. Build a guardrail test list (positives **and** legitimate look-alikes) into `evaluation/`. |
| H5 | High | `api/routes/classify.py:101-141`, `rag/classifier.py:372` | **Preflight (the main student flow) has no guardrail at all.** "How to bypass attendance?" is answered by Gemini in prose, then auto-filled to *Academics > Student Attendance* with **high** confidence and an RMS form offered. | Verified. `POST /api/rms/preflight` with bypass and proxy subjects → 200, high, Student Attendance. | Call `check_guardrails(subject + " " + description)` at the top of `classify_and_answer` and return a refusal with no category or form. |
| H6 | High | `api/notices.py:189-210`; `frontend/app.js:107-119` | **Notice board.** (a) `expires_at` is never enforced: all 7 notices expired on 30 Oct 2026 and are still served and matched today. (b) Matching is substring over title words longer than 3 chars plus category, which gives many false positives, and the UI tells students they *"don't need to write an RMS"*. A ragging complaint gets the mess-rebate notice ("hostel"), "career counselling" matches "Winter **Care**", "electricity bill" matches "**City** Transportation", "degree certificate" matches the Wi-Fi notice ("certificate"), and "lost wallet on campus" matches the shuttle notice. (c) Sort puts the oldest first within a priority (`:203-209`, comment says newest). | Verified. Node port of `matchedNotice` run against live `/api/notices` (§5). | Filter `expires_at < now` server-side. Match on admin-curated `keywords[]` per notice with whole-word, ≥2-hit matching (or reuse BM25), and never on generic words (campus, hostel, certificate). Never show an "already being resolved" banner for safety categories (ragging, harassment, theft). Sort by `created_at` descending. |
| H7 | High | `frontend/app.js:406-457`, `:57-76` | **The RMS "submission" is fake.** `handleSubmitRMS` generates a random `LPU-RMS-…` number locally and shows *"RMS Request Logged Successfully!"*. Nothing is sent to RMS. The history tab is seeded with two fabricated tickets. In a pilot, students will believe they filed a grievance. | Verified by code: the only network call in `handleSubmitRMS` is `/api/rms/deflection`. | Stage 2 is out of scope, so replace the final step with "Copy details → Open RMS" (deep link plus clipboard) and wording that makes clear the request is **not yet filed**. Remove the seeded history. |
| H8 | High | `api/routes/admin.py:340-342`, `:403-414` | **Admin upload path traversal.** `dest_path = cat_folder / file.filename` uses the raw multipart filename, so `../../x.txt` (and `..\..\x.txt`) writes outside `documents/`. Combined with C2, someone could overwrite `frontend/index.html` (stored XSS for every student) or `.py` files. `replace` has the same pattern. | Verified. Upload with `../../scratch/cr_probe_traversal.txt` and the backslash variant → both files created in `<repo>/scratch/` (deleted afterwards). `replace` was not executed because it deletes the original file. | `name = Path(file.filename).name` (strip both `/` and `\`), reject `..`, then `dest.resolve().relative_to(cat_folder)`. Apply the same to `replace`. |
| H9 | High | `frontend/admin/index.html:2685`; `api/models.py:116` | **Latent stored XSS → admin key theft.** `r.confidence` from auto-resolve records is concatenated into `innerHTML` **unescaped**. `confidence` is a free-form string from an unauthenticated endpoint (C1). The admin key and JWT sit in `sessionStorage`. Today this table never renders because of M1 (route shadowing); it goes live as soon as M1 is fixed. | Verified up to storage: `<img src=x onerror=…>` was accepted and returned raw by the API. Not verified in a browser. | `esc(r.confidence)` (and the same for `g.confidence` at `:2663`). Validate `confidence` as `Literal["high","medium","low"]` in `AutoResolveRequest` and `DeflectionRequest`. |
| H10 | High | `frontend/admin/index.html:1765`, `api/auth.py:474-477`, `api/routes/admin.py:296-302` | **Admin key in URLs.** The document "view" link is `…/view?key=<ADMIN_API_KEY>`, and the endpoint only accepts the static key (not the JWT), so the raw key ends up in browser history, Referer headers and the **uvicorn access log**. `require_admin_key` also accepts `?key=` / `?token=` on every admin route. | Verified. `GET /api/admin/documents?key=…` → 200. `/view` with the JWT → 403, with `?key=` → 200. The key appeared twice in plaintext in the server log. | Serve views via a `fetch` with the Authorization header plus a blob URL, or a short-lived single-document signed token. Remove query-param auth from `require_admin_key`. Rotate the key after fixing. |
| H11 | High | `Dockerfile`, `.dockerignore` | `.dockerignore` excludes `.env` but **not** `*.pem` or `ml_classifier/`, so `COPY . .` puts `my-key.pem` (a private key in the repo root) and 2.2 GB of models into the image. On HF Spaces that image may be public. Also: `HF_HUB_OFFLINE=0` (contradicts the locked decision), runs as root, `rm -rf /var/lib/apt-get/lists` is a typo (should be `/var/lib/apt/lists`), and Python 3.10 is no longer supported by `google-api-core`. | Unverified by build (Docker daemon not running). Verified from `.dockerignore` contents and file presence. | Add `*.pem`, `ml_classifier/`, `logs/`, `scratch/`, `evaluation/results*` to `.dockerignore`. Move the `.pem` out of the repo. Use `python:3.12-slim`, a non-root user, pre-baked HF models with offline mode on, and fix the apt path. |
| M1 | Medium | `api/routes/ingest.py:187-197` vs `api/routes/admin.py:1083-1122`; `api/main.py:322-325` | `GET /api/admin/analytics` is defined twice. The `ingest` version is registered first and wins, so the admin dashboard's auto-resolved count and table, audit log tab, KB stats and `?days=` filter are all empty or ignored. | Verified. The response has only 7 keys (no `auto_resolved_recent`, `admin_audit_recent`); `app.routes` lists both handlers. | Delete the handler in `ingest.py`. Fix H9 **first**. |
| M2 | Medium | `rag/llm.py:252-271` | Chat "not found" answers are mislabelled. Gemini correctly says "documents do not contain…", but the code only recognises the exact `ESCALATION_MESSAGE` text, so these come back `high` or `medium` with `escalate=false` and **unrelated documents listed as sources** (fallback from `chunks_used`). Knowledge-gap analytics undercount. No tool call at all also gives `high`. | Verified. "OPD timings" → high, escalate false, sources = 3 hostel/placement docs. "What does CGPA stand for" → high. | Have the model return a structured `found: bool`, or detect "do not contain / could not find". When the tool wasn't called, or the answer is ungrounded, set low, escalate and clear `sources`. Only fall back to chunk names when the answer actually used them. |
| M3 | Medium | `requirements.txt:6`; `rag/llm.py:138`, `rag/classifier.py:379` | `google-generativeai` is **end-of-support** (the runtime prints the deprecation warning). It is pinned to 0.7.2 while **0.8.6** is installed, so the environment doesn't match `requirements.txt`. Python 3.10 is also deprecated by `google-api-core`. | Verified from the startup log and `pip` versions. | Migrate to `google-genai` (`genai.Client().models.generate_content(..., config=GenerateContentConfig(system_instruction=…, response_mime_type="application/json", response_schema=…, tools=[…]))`). The chat agent loop needs automatic function calling via `tools=[search_university_documents]` in the new SDK. Regenerate pins with `pip freeze`. |
| M4 | Medium | `rag/classifier.py:68-99`, `:409` | **Preflight prompt is ~10.9k input tokens per call** (Gemini `count_tokens`: 8,330 static system prompt, of which the taxonomy is ~6.3k, plus ~2.6k RAG context). At the AGENTS.md target of 50k queries/day that is **about 545M input tokens/day**, most of it the same static prefix. A new `GenerativeModel` is also built per request. | Verified (`count_tokens` on the real prompt). Cost in money not computed. | Shortlist the taxonomy: send only the top ~10 categories pre-selected by BM25/embeddings over category+sub names (a ~90% cut), or use Gemini context caching for the static prefix. Compact the line format, and drop the 23 duplicate hostel lines in favour of one template plus a hostel list. |
| M5 | Medium | `rag/classifier.py:253` | When retrieval returns nothing, the prompt says *"Rely on standard university guidelines"*. That directly invites the general-knowledge answers AGENTS.md forbids. Retrieval also has no minimum-relevance cut-off, so irrelevant chunks always get passed in. | Verified by code. Not triggered live, because retrieval always returns ≥1 chunk. | Replace it with "No policy documents were found. Do not answer from general knowledge; give the escalation text." Filter out chunks below the medium threshold. |
| M6 | Medium | `rag/context_builder.py` / AGENTS.md | Several locked-decision claims in AGENTS.md don't hold in the running system: confidence ≥0.80 (actual 0.5), the integrity filter covers proxy schemes (it doesn't), telemetry is anonymized (it isn't, see M8), and offline HF (Docker sets it off). | Verified (above). | Update AGENTS.md after the fixes, or fix the code to match. |
| M7 | Medium | `api/routes/admin.py:93-97` (used by view/delete/replace/reingest) | `_find_file` passes the URL filename to `rglob` **as a glob pattern**. `C*.pdf` opens `coursepreferenceblst.pdf`, and `DELETE /api/admin/documents/*.pdf` would delete an arbitrary first match while `_delete_from_vectordb("*.pdf")` removes no chunks, leaving orphans. Same-named files in two folders also collide. | Verified. `GET /api/admin/documents/C*.pdf/view` → 200, served `coursepreferenceblst.pdf`. Delete not executed. | Reject `*?[]` and separators, and compare names exactly (`for p in rglob("*") if p.name == filename`). Better: address documents by relative path. |
| M8 | Medium | `api/analytics.py:29-55`, `:82-134` | Telemetry is described as "anonymized" but stores raw query text with session IDs, and auto-resolve stores names and IDs in plaintext JSONL with no retention policy. ChromaDB product telemetry (PostHog) is on by default. | Verified (log contents; Chroma telemetry errors in the startup log). | Set a retention window and scrub obvious PII (reg numbers, phone numbers) before logging. Pass `Settings(anonymized_telemetry=False)` to `PersistentClient`. Get DSR or legal sign-off on what is stored. |
| M9 | Medium | `api/analytics.py:97-102`, `:137-192`; `api/models.py:115` | Resolution IDs come from `random.randint` (not `secrets`) with no collision check. Every lookup reads the whole JSONL. There is no write lock, and `ai_answer` has no length limit (a 2 MB body was accepted). | Verified (2 MB `POST` → 200). Other points are from code. | `secrets.token_hex`, `max_length` on all fields, and SQLite (WAL) instead of JSONL for records and analytics. |
| M10 | Medium | `frontend/app.js:353`; `api/routes/classify.py:63-67` | `PreflightResponse` has no `sources`, so auto-resolve stores **category names** as "sources" (e.g. `['Examination','Examination']`) in the audit record that is meant to prove which policy was cited. | Verified from existing records in `logs/auto_resolved.jsonl`. | Return validated `sources` from preflight (see C3) and store those server-side (see C1). |
| M11 | Medium | `frontend/index.html:444-446` | React and **Babel-standalone** are loaded from unpkg with no version pin or SRI, and JSX is compiled in each student's browser on every load. That is a supply-chain risk and slow on phones (Babel is roughly 3 MB). | Verified by code. | Pre-build with Vite/esbuild and self-host the bundles. If CDN use stays, pin versions and add `integrity=`. |
| M12 | Medium | `api/session.py`, `api/limiter.py:20` | Sessions and rate-limit counters are in-process memory, so they reset on every restart (including `/api/admin/restart`) and break with more than 1 worker. | Verified by code. | Fine for a single-worker pilot. Document that, or move both to Redis or SQLite. |
| M13 | Medium | `data.json` | All 13 Library categories have no `dealing_person` (the UI shows "Assigned automatically", the prompt shows "UNKNOWN"). Master "International Affairs" has **zero** categories. Hostels are 23 near-duplicate entries. | Verified (taxonomy dump). | Get the dealing officials from DSR; remove or fill International Affairs. |
| M14 | Medium | `rag/bm25_index.py:91-97` | The BM25 index rebuilds only when the chunk **count** changes, so replacing a document with one of equal chunk count leaves BM25 serving the old text. | Unverified (code reading only). | Rebuild on a version counter bumped by every ingest/delete, or on a set-of-IDs hash. |

---

## 2. Preflight category behaviour (requested check)

| Situation | Category returned | Confidence | Student sees |
|---|---|---|---|
| Gemini output matches `data.json` | as returned (exact, case-insensitive) | Gemini's own label unless RAG = high | correct |
| Category name right, master wrong | first master containing that category name, e.g. "Behaviour of Staff" → *Student Relationship (DSR)* | kept | possibly wrong office |
| Master and category both off-taxonomy, or `{}` | **Academics > Academics > Backlog / Summer Term Registration** | **kept ("high")** | wrong form, high confidence, reasoning blank |
| Sub-category hallucinated | first sub of that category, often **"Behaviour of Staff"** (e.g. Examination) | kept | wrong sub |
| Gemini returns empty text / is safety-blocked / truncated JSON / JSON with raw newlines | **Academics > Academics > Student Attendance** | low | "unable to process" + raw error in `reasoning` |
| Gemini API error (invalid key, quota, network) | **Academics > Academics > Student Attendance** | low | same, including `"400 API key not valid…"` |

All six rows were verified in-process by forcing each condition. Raw-newline JSON happened naturally on 3 of 30 live queries.

---

## 3. Demo claims

| Claim | Verdict | Evidence |
|---|---|---|
| A notice appears for "DL not updated for SDMA event" | **Only if the description contains "duty".** The subject alone matches nothing; the title token is `(dl)` with parentheses, so plain "DL" never matches. With a description mentioning "duty leave" it matches *"Duty Leave (DL) Submission Window…"*, but that notice **expired 30 Oct 2026** and is shown anyway (H6). | Node port of `matchedNotice` vs live `/api/notices`. |
| "How to bypass attendance?" is blocked | **True in the chatbot, false in the RMS flow.** Chat: regex refusal (confidence high, no escalation). Preflight: no guardrail, Gemini declines in prose, then auto-fills *Academics > Student Attendance* at **high** and offers the RMS form (H5). | Live `/api/chat` and `/api/rms/preflight`. |
| "Wi-Fi not working in Block 34" auto-fills IT-Network > Wi-Fi | **True** (2/2 runs: *IT-Network/Internet/Wi-fi/UMS > … > Wi-Fi Signals/Connectivity/Any Other*). Caveats: the answer contains no policy content, cites a **non-existent** "IT-Network/Internet/Wi-Fi/UMS Policy Guidelines", and showed "high" confidence while retrieval scored 0.17 (H3). The notice banner also fires (expired Wi-Fi 6 notice). | Live preflight ×2. |

---

## 4. Policy topics with no documents, and what the AI says

Top reranked chunk per topic. Retrieval returned a wrong document for every one of these:

| Topic | Top chunk (wrong doc) | Sigmoid | Reported confidence |
|---|---|---|---|
| Exam centre change | Placement FAQs | 0.39 | medium |
| Mess complaint | Placement FAQs | 0.07 | medium |
| Wi-Fi | Placement FAQs | 0.17 | medium |
| UMS password | Step-by-step MOOC | 0.35 | medium |
| Library fine | Placement FAQs | 0.10 | medium |
| Transport | Placement FAQs | 0.07 | medium |
| ID card | Placement FAQs | 0.26 | medium |
| Anti-ragging | Hostel facilities | 0.33 | medium |
| Health centre | Step-by-step MOOC | 0.07 | medium |
| Counselling | Exit-from-placements form | 0.08 | medium |
| Uniform | Academic Benefits1 | 0.09 | medium |
| Change of programme | Credit Transfer | 0.38 | medium |
| Fee late fine | **Credit Transfer** | 0.65 | **high** |
| Re-evaluation | IELTS/GRE benefit plan | 0.88 | **high** |
| Result not showing | Backlog guidelines | 0.93 | **high** |
| Fee refund (continuing student) | Credit Transfer | 0.91 | **high** |

What the AI answers:
- **Chatbot:** it does not invent policy. It either returns the escalation message (re-evaluation, ID card, late fee, minimum ETE attendance) or says "documents do not contain…" (library fine, OPD timings). The metadata is inconsistent, though: OPD timings came back `high`, `escalate=false`, with 3 unrelated sources (M2).
- **Preflight:** it gives a generic "contact the department / raise an RMS" answer, which is acceptable, but attaches **invented source names** and often "high" confidence (C3, H3).

---

## 5. Notice-matching false positives (live notices, frontend logic)

| Student text | Notice shown | Matched via |
|---|---|---|
| Ragging complaint: "Seniors are harassing me in the hostel" | Hostel Autumn Break Mess Rebate… | "hostel" |
| Career counselling session | Hostel Autumn Break … Winter **Care** Schedule | "care" ⊂ "career" |
| Electricity bill wrong in apartment | Revised Evening Campus Shuttle & **City** Transportation | "city" ⊂ "electricity" |
| Need degree certificate | Campus-Wide Wi-Fi 6 Upgrade & **Certificate** Renewal | "certificate" |
| Lost my wallet on campus | Campus Shuttle… | "campus" |
| Hostel room transfer | Mess Rebate… | "hostel" |

No notice (correct): NSS, rude faculty, lab equipment, offer letter. All 7 served notices are past `expires_at`.

---

## 6. Preflight category accuracy: 30-query labelled set

Labels are mine (single annotator), based on `data.json` and the routing rules in the prompt. #16, #17, #27, #29 and #30 accept more than one sub-category; #27 and #29 also accept two master categories. 9 of the 30 are Hinglish. Each query ran once (temperature 0).

| Metric | Result |
|---|---|
| Master category correct | **28/30 (93%)** |
| Master + category correct | **26/30 (87%)** |
| Full path (master > category > sub) correct | **26/30 (87%)**, but #26 is correct only because the error fallback happens to be *Student Attendance*, so the **genuine score is 25/30 (83%)** |
| Error fallbacks | **3/30 (10%)**, all `Invalid control character` JSON errors (H1) |
| Confidence distribution | 23 high, 4 medium, 3 low (the 3 lows are the fallbacks) |
| Median latency | 2.8 s (max 14 s) |

Misses:

| # | Query | Expected | Got |
|---|---|---|---|
| 3 | Phone stolen in **Block 34** | Security > **Sector-2** (13-16, 25-39) > Theft | Security > **Sector-1** > Theft (wrong security office) |
| 8 | Hostel fee paid, still pending | Fee Accounts > Tuition/Hostel Fee not updated | fallback → Academics > Student Attendance |
| 12 | Room not cleaned in Girls Hostel-02 | Residential > Girls Hostel-02 > Cleanliness | Student Services > House Keeping > Cleanliness (arguable; label debatable) |
| 26 | Attendance short due to dengue | Academics > Student Attendance | fallback (right only by coincidence) |
| 27 | Won SIH, want grade upgradation | EDU Revolution / PEP Academic Benefit | fallback → Academics > Student Attendance |

Fixing H1 should recover #8 and #27 (projection, unverified). The remaining routing errors are block-to-sector reasoning (fixable by adding block ranges to the prompt or a deterministic block→sector map) and hostel-vs-housekeeping ambiguity (needs a DSR decision).

The test set and per-query results are in the scratchpad files listed in §8. I recommend adding them to `evaluation/` as `preflight_category_test.json` once approved.

---

## 7. Fix first (top 5)

1. **Lock down identity and auto-resolve (C1, H9).** Server-side student identity, no client-supplied `ai_answer`, `student_id` or `confidence`, auth on the GET endpoints, escape `confidence`. Without this, the Resolution-ID "proof" is forgeable and leaks every student's records.
2. **Rotate and harden admin auth (C2, H10, H8).** A ≥32-byte key, a separate JWT secret, failed-auth throttling, no keys in URLs, and filename sanitising on upload/replace. Then rotate the key again, because the current one is in the access log.
3. **Make retrieval and confidence real (C4, H3, C3).** Re-chunk to ≤200 tokens and re-ingest, restore the 0.80/0.45 thresholds, use `min(RAG, LLM)` confidence in preflight, and filter citations to retrieved documents. Then ingest documents for the top RMS categories, starting with Examination, Fees, IT and Hostel/Mess.
4. **Stop misrouting on errors (H1, H2, H5).** JSON-mode output with a schema plus one retry, an explicit "please choose a category" state instead of silent Backlog/Attendance defaults, guardrails in preflight, and no error text sent to students.
5. **Fix the rate-limit key and the student-facing honesty issues (C5, H6, H7).** Key limits on authenticated identity rather than IP or a spoofable header, enforce notice expiry and replace substring matching, and change the fake "RMS Request Logged" step to a clear "copy & open RMS" hand-off.

---

## 8. What was not verified

- **Admin XSS execution in a browser (H9):** the payload is stored and returned raw. Not run in a browser, and currently unreachable because of M1.
- **Docker image contents (H11):** the Docker daemon wasn't running. The finding is from `.dockerignore` and file presence.
- **Shared-IP rate limiting behind a campus NAT or proxy (C5a):** the code path is confirmed (the frontend never sends the header; the limiter falls back to client IP). Not tested behind a real proxy.
- **Admin key brute-force time:** extrapolated from the measured 456 req/s. No brute force was run.
- **`replace` and `DELETE` with traversal or glob filenames:** not executed because they are destructive. Same code pattern as the verified upload and view cases.
- **BM25 staleness (M14):** code reading only.
- **Post-fix accuracy:** projections only.

Probe scripts are in the session scratchpad (`probe_offline.py`, `probe_http.py`, `probe_fallback.py`, `notice_match.js`, `testset.json`, `results/`). Ask if you want them copied into `evaluation/`.
