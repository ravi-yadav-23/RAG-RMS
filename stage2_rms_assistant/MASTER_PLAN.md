# Stage 2 — RMS Pre-Filing Assistant
## Master Implementation Plan

> **Author:** Ravi Dahiya | ravidahiya9350@gmail.com
> **Project:** UniAssist AI → RMS Smart Pre-Filing Layer
> **Built on top of:** Stage 1 RAG chatbot (already production-ready)
> **Last updated:** September 2026

---

## What We Are Building

A **3-screen AI-powered assistant** that sits BEFORE a student files an RMS ticket.

### The Core Idea (In One Sentence)
> Student describes their problem in plain language → AI tries to answer it instantly → If not satisfied, the RMS form is **auto-filled** with the correct category, subcategory, dealing official, and a pre-written description.

### The Three Problems We Solve

| # | Problem | Current Impact | Our Solution |
|---|---|---|---|
| 1 | **Wrong category selection** | Faculty wastes time forwarding; resolution delayed | AI detects correct category from plain-language description |
| 2 | **Repetitive mass RMS** (e.g. 500 DL queries after one event) | DS-1 copy-pastes same reply 500 times | AI answers instantly; only genuine unresolved cases file RMS |
| 3 | **Low-rating review burden** | DS-2 manually reviews every rating ≤3 | (Phase 3-future) Auto-classify: frustration vs genuine complaint |

---

## User Flow — The 3 Screens

```
SCREEN 1 — Student Types
┌─────────────────────────────┐
│  Subject                    │
│  [                        ] │
│                             │
│  Description                │
│  [                        ] │
│  [500 characters left      ]│
│                             │
│    [Check with AI First →] │
└─────────────────────────────┘
         |
         v  ONE Gemini API call does TWO things simultaneously:
         |  → Generates answer (like faculty would reply)
         |  → Detects correct category + subcategory + dealing official
         |
SCREEN 2 — AI Answer
┌─────────────────────────────┐
│  📋 Response to your query  │
│                             │
│  "Your DL will be updated   │
│   within 3-5 working days   │
│   after event logs are      │
│   verified..."              │
│                             │
│  Sources: Academic Policy   │
│  2026, Section 7.3          │
│                             │
│ [✅ Satisfied] [📝 File RMS]│
└─────────────────────────────┘
         |
    If NOT SATISFIED
         v
SCREEN 3 — Auto-Filled RMS Form
┌─────────────────────────────┐
│  Master Category            │
│  [Acad. & Admin Issues  v]  │  <- AI filled (highlighted)
│                             │
│  Category                   │
│  [PEP Classes           v]  │  <- AI filled (highlighted)
│                             │
│  Sub Category               │
│  [Duty Leaves           v]  │  <- AI filled (highlighted)
│                             │
│  Dealing Official           │
│  [Suman Lata : 31902    v]  │  <- AI filled (highlighted)
│                             │
│  Contact Number *           │
│  [                        ] │  <- student fills
│                             │
│  Subject *                  │
│  [DL not updated after..  ] │  <- pre-filled from Screen 1
│                             │
│  Description *              │
│  [I attended the event.. .] │  <- pre-filled from Screen 1
│                             │
│  Supporting Document        │
│  [Choose File] No file..    │  <- optional
│                             │
│         [SUBMIT RMS]        │
└─────────────────────────────┘
```

---

## Architecture — What Gets Added to the Project

### New Files (drop in, zero conflict with Stage 1)

```
RAG-RMS-main/
├── data/
│   └── rms_categories.json         NEW: Full RMS taxonomy (master → cat → subcat → official)
│
├── rag/
│   └── classifier.py               NEW: Gemini dual answer+classify prompt engine
│
├── api/
│   └── routes/
│       └── classify.py             NEW: POST /api/rms/preflight endpoint
│
├── stage2_rms_assistant/           THIS FOLDER — planning only, not served
│   ├── MASTER_PLAN.md
│   ├── PROGRESS_LOG.md
│   └── data/
│       └── rms_categories_draft.json
│
└── frontend/
    ├── index.html                  MODIFY: add "File RMS" tab with 3-screen flow
    ├── app.js                      MODIFY: add classifyAndAnswer(), screen transitions
    └── style.css                   MODIFY: LPU-style components for 3-screen flow
```

### Modified Files (minimal, surgical changes)
- `api/main.py` — 2 lines: import classify router + include_router(classify_router)
- `frontend/index.html` — new tab section appended at end of body
- `frontend/app.js` — new functions appended at bottom
- `frontend/style.css` — new component styles appended at bottom

### NOT TOUCHED (Stage 1 remains 100% intact)
- All of `rag/llm.py`, `rag/retriever.py`, `rag/reranker.py`, `rag/bm25_index.py`
- All of `rag/query_processor.py`, `rag/context_builder.py`
- All of `ingestion/` folder
- All of `api/routes/chat.py`, `api/routes/ingest.py`
- `api/session.py`, `api/analytics.py`, `api/auth.py`
- Existing chatbot tab in frontend

---

## The Single API Endpoint

### POST /api/rms/preflight

**Request:**
```json
{
  "subject": "My duty leave is not updated after attending the LPU Fest event",
  "description": "I attended the mandatory LPU Fest event on 28th August from 10am to 4pm. My class of Software Engineering was going on at the same time. My DL is still not showing. My attendance is at 72% and I need this DL urgently.",
  "session_id": "student_abc123"
}
```

**Response:**
```json
{
  "answer": "Duty leaves for university events are updated within 3-5 working days after the event coordinator submits attendance logs to the academic section. If it has been more than 5 working days, file an RMS.\n\n**Sources:** Academic Policy 2026, Section 7.3",
  "confidence": "medium",
  "deflected": false,
  "rms_suggestion": {
    "master_category": "Academic and Administrative Issues",
    "category": "PEP Classes",
    "sub_category": "Duty Leaves",
    "dealing_official_name": "Suman Lata",
    "dealing_official_code": "31902",
    "suggested_subject": "DL not updated after attending LPU Fest on 28th August",
    "reasoning": "Student attended a university event and DL was not updated — falls under PEP Classes > Duty Leaves."
  }
}
```

**Deflection logic:**
- If `confidence == "high"` → encourage student to mark Satisfied
- If student clicks Satisfied → log `deflected: true` to analytics
- If student clicks File RMS → show Screen 3 with auto-filled form

---

## Gemini Prompt Strategy — Dual Task in One Call

### Why one call for both answer AND classify?
- Cost efficient: avoid doubling API calls at 50k/day scale
- Context coherent: same understanding used for both tasks
- Faster UX: single API round-trip

### Prompt Structure (rag/classifier.py)
```python
CLASSIFIER_SYSTEM_PROMPT = """
You are UniAssist AI, the official first-level support assistant for Lovely Professional University.

When a student submits a query, you MUST do TWO things simultaneously:

1. ANSWER: Give an instant, accurate, faculty-toned answer based ONLY on the university 
   documents and policies provided. Include citations. If you cannot answer from the 
   provided context, say so clearly and recommend filing an RMS.

2. CLASSIFY: Identify the most appropriate RMS category for this query from the 
   provided RMS categories taxonomy.

Respond ONLY in this exact JSON format:
{
  "answer": "<your answer here>",
  "confidence": "<high|medium|low>",
  "rms_suggestion": {
    "master_category": "<exact name from taxonomy>",
    "category": "<exact name from taxonomy>",
    "sub_category": "<exact name from taxonomy>",
    "dealing_official_name": "<name from taxonomy>",
    "dealing_official_code": "<code from taxonomy>",
    "suggested_subject": "<clean formal subject for RMS, max 80 chars>",
    "reasoning": "<one sentence: why this category was chosen>"
  }
}
"""
```

---

## RMS Categories JSON Structure

```json
{
  "version": "1.0",
  "last_updated": "2026-09",
  "master_categories": [
    {
      "id": "academic_admin",
      "name": "Academic and Administrative Issues",
      "categories": [
        {
          "id": "pep_classes",
          "name": "PEP Classes",
          "sub_categories": [
            {
              "id": "duty_leaves",
              "name": "Duty Leaves",
              "dealing_official": {
                "name": "Suman Lata",
                "code": "31902"
              }
            },
            {
              "id": "attendance_dispute",
              "name": "Attendance Dispute / Correction",
              "dealing_official": {
                "name": "Raj Kumar",
                "code": "31456"
              }
            }
          ]
        },
        {
          "id": "examination",
          "name": "Examination",
          "sub_categories": [
            {
              "id": "reappear_registration",
              "name": "Reappear Registration",
              "dealing_official": {
                "name": "Exam Section Head",
                "code": "21001"
              }
            },
            {
              "id": "grade_dispute",
              "name": "Grade / Marks Dispute",
              "dealing_official": {
                "name": "Exam Controller",
                "code": "21002"
              }
            }
          ]
        },
        {
          "id": "fee_accounts",
          "name": "Fee and Accounts",
          "sub_categories": [
            {
              "id": "scholarship_credit",
              "name": "Scholarship Credit Issue",
              "dealing_official": {
                "name": "Accounts Section",
                "code": "41001"
              }
            }
          ]
        }
      ]
    },
    {
      "id": "maintenance",
      "name": "Maintenance / Electrical Complaints",
      "categories": [
        {
          "id": "hostel_maintenance",
          "name": "Hostel Maintenance",
          "sub_categories": [
            {
              "id": "electrical_issue",
              "name": "Electrical Issue",
              "dealing_official": {
                "name": "Maintenance Dept",
                "code": "51001"
              }
            }
          ]
        }
      ]
    }
  ]
}
```

**NOTE:** This is a skeleton. Full categories with real LPU dealing officials to be filled in Phase 3 (Week 3). Requires accessing RMS portal or getting the officials list from DSR department.

---

## Frontend Design Specifications

### Design Language — LPU Portal Style
Match the screenshots of the real LPU RMS portal exactly.

| Token | Value | Usage |
|---|---|---|
| Primary (Orange) | `#E8571E` | Buttons, active tabs, highlights |
| Primary dark | `#C44A18` | Button hover states |
| Navy | `#1a3a6b` | Header, headings |
| Background | `#5b8dae` / `#4a7d9e` | Page background (steel blue, matches portal) |
| Card | `#FFFFFF` | Form cards, answer cards |
| Auto-fill highlight | `#FFF3ED` | AI-filled fields tinted background |
| Auto-fill border | `#E8571E` | Left border on AI-filled fields |
| Font | System stack + Inter | Body text |
| Border radius | `4px` (forms), `8px` (cards) | Keep it institutional, not bubbly |

### Header Bar
- LPU logo (left) — orange circular logo
- "Relationship Management System (RMS)" title (center)
- "UMS Home" link (right)
- Orange gradient bottom border

### Tab Bar
- "Log Request" tab (icon: chat bubble)
- "RMS History" tab (icon: list icon)
- Active tab: bottom border orange, icon orange
- Inactive tab: grey

### Screen 1 — Query Input Form
- Disclaimer text (matching real LPU format — checkmark bullets)
- Message Type radio buttons: Grievance / Assistance / Enquiry / Feedback / Positive Feedback
- "AI Pre-Check" badge (new — not in original portal)
- Subject field
- Description textarea (500 char counter)
- "Check with AI First" primary button (orange)
- Subtle note: "Our AI will try to answer this instantly before filing"

### Screen 2 — AI Answer Panel
- Clean white card
- AI response header: university seal icon + "UniAssist AI Response"
- Answer text (markdown rendered)
- Confidence badge: green / yellow / red pill
- Sources section (collapsible accordion)
- Two buttons side by side:
  - `✅ My issue is resolved` (green outline)
  - `📝 I still need to file RMS →` (orange filled)
- Below: "This response was generated from official university documents"

### Screen 3 — Auto-Filled RMS Form
- Matches the real portal form layout EXACTLY (see screenshots)
- AI-filled fields: light orange background tint + small "AI Suggested" badge
- Dropdowns are editable (student can correct)
- Contact number field blank (mandatory)
- Subject + Description pre-filled from Screen 1
- Supporting document upload
- Save + Reset buttons (matching real portal)
- Warning note: "Please verify the AI-suggested category before submitting"

---

## Build Timeline

### Week 1 — Backend Classifier
**Goal:** POST /api/rms/preflight returns correct JSON

Tasks:
- [ ] Create data/rms_categories.json (skeleton — real data in Week 3)
- [ ] Create rag/classifier.py (Gemini dual-task prompt)
- [ ] Create api/routes/classify.py (FastAPI endpoint)
- [ ] Register in api/main.py (2 lines)
- [ ] Test with 10 manual queries via Swagger /docs

Acceptance: Endpoint responds with valid JSON, category matches expectation for 8/10 queries.

### Week 2 — Frontend 3-Screen Flow
**Goal:** Complete UI in browser, wired to backend

Tasks:
- [ ] Add CSS tokens (LPU color palette) to style.css
- [ ] Build Screen 1 HTML + CSS
- [ ] Build Screen 2 HTML + CSS
- [ ] Build Screen 3 HTML + CSS (replicate real form)
- [ ] Write classifyAndAnswer() function in app.js
- [ ] Write screen transition logic (1 → 2 → 3)
- [ ] Wire Screen 3 fields to API response
- [ ] Add "File RMS" tab to existing index.html tab bar

Acceptance: Full flow works end-to-end in browser. All 3 screens render correctly.

### Week 3 — Real RMS Categories Data
**Goal:** All LPU categories/subcategories with real dealing officials

Tasks:
- [ ] Collect all master categories from DSR department
- [ ] Map all categories + subcategories
- [ ] Add dealing official names + codes for each subcategory
- [ ] Populate rms_categories.json fully
- [ ] Re-test classifier with real categories

Acceptance: All LPU categories present. Classifier uses real official names.

### Week 4 — Testing & Accuracy Tuning
**Goal:** Category prediction accuracy >= 85% on real queries

Tasks:
- [ ] Collect 50 real student queries from RMS history
- [ ] Label each with correct category (ground truth)
- [ ] Run classifier on all 50
- [ ] Calculate accuracy per master category
- [ ] Identify failure patterns
- [ ] Refine Gemini prompt for failures
- [ ] Create evaluation/eval_classifier.py

Acceptance: >= 85% accuracy across all categories. Documented failure cases.

### Week 5 — Deflection Analytics
**Goal:** Measure how many RMS tickets we prevent

Tasks:
- [ ] Log deflected: true/false to query_analytics.jsonl
- [ ] Add deflection_rate to GET /api/admin/analytics
- [ ] Add deflection chart to admin dashboard
- [ ] Calculate: queries resolved by AI / total queries submitted to pre-filer

Acceptance: Analytics endpoint shows deflection rate. Baseline established.

---

## Future Features (After Stage 2 is Live)

### Feature A — Auto-Suggested Closing Remarks
For DS-1 (Deputy Secretary who replies to RMS):
- When typing reply, AI suggests a formal closing remark based on:
  - Ticket subject + description
  - Historical closing patterns for same category
  - Your closing-remarks rulebook (Withdrawal → Resolution → Upcoming Resolution)
- DS-1 clicks "Accept" or edits
- Prevents "Resolved" placeholders that hurt scorecard

**Training data:** Last 12 months of closed tickets + closing remarks (you already have this corpus)
**Interface:** DS-1 panel (not student-facing)
**Integration point:** On the RMS reply form

### Feature B — Early Warning Cluster Detection
Real-time monitoring that flags emerging mass issues BEFORE they explode.

Example: "23 tickets about MARS platform login in last 4 hours across 3 blocks"

Implementation:
- Sliding 4-hour window on incoming ticket embeddings
- Cluster emerging similar tickets
- Threshold: > N similar tickets in T hours → push alert to DS-2
- Alert shows: topic, count, affected blocks, suggested mass-reply

**Novel for LPU** — makes DSR proactive vs reactive.

### Feature C — Low-Rating Auto-Classification
For DS-2 reviewing tickets rated <= 3:

AI classifies each as:
- GENUINE: Answer was wrong/inadequate → DS-1 gets penalty
- FRUSTRATION: Answer was correct but student unhappy → no penalty
- AMBIGUOUS: Needs manual DS-2 review

**Training data:** Historical low-rating adjudications by DS-2
**Saves:** Most of DS-2's routine review time for clear-cut cases
**Keeps human in loop:** DS-2 only manually reviews "AMBIGUOUS" cases

---

## Rules For This Stage 2 Implementation

- DO NOT auto-submit RMS without student clicking SUBMIT on Screen 3
- DO NOT store student description text beyond the current session
- When classifier confidence < 70%, show top 3 category options (not just 1)
- DO NOT remove Stage 1 chatbot tab — both features coexist
- ALWAYS read categories from rms_categories.json — no hardcoding
- NEVER skip Screen 2 (AI answer) — deflection is the primary goal
- Stage 1 code is NOT modified except the 2-line router registration in main.py

---

## Open Questions (Resolve Before Coding)

1. **Real dealing officials list?**
   Do you have a PDF/export of all LPU RMS categories with dealing official names + codes?
   This is required for rms_categories.json Week 3 work.

2. **RMS API for auto-submission?**
   Does the university have an API endpoint for submitting RMS tickets?
   OR will Screen 3 be a display-only form that student submits manually on the LPU portal?

3. **Frontend deployment scope:**
   Does this run as a standalone page at a university URL?
   OR is it embedded inside the LPU portal / UMS Touch?

4. **Authentication for demo:**
   Keep the current "enter your name" approach for the demo?
   OR wire to the LPU SSO that University IT is setting up?

5. **Historical RMS ticket data access:**
   For Feature A (closing remarks) and Feature C (low-rating classifier):
   Do you have exported RMS ticket data? What format? How many records?

