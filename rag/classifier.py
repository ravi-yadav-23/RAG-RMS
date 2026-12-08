"""
rag/classifier.py — RAG-Powered Dual-Task Classifier & Resolver

Combines:
  1. Full RAG Hybrid Retrieval: ChromaDB Semantic Search + BM25 Keyword Search
  2. Cross-Encoder Reranking: Calibrated relevance scoring
  3. Single Gemini Flash call that simultaneously:
       a) Answers the student's problem using actual retrieved university policy documents
       b) Classifies the query into the exact RMS category/subcategory/dealing official from data.json
"""

import json
import logging
import re
from pathlib import Path
from typing import Optional

import config
from rag.retriever import retrieve
from rag.reranker import rerank, assess_confidence

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Load RMS categories taxonomy once at import time
# ─────────────────────────────────────────────────────────────────────────────

_DATA_JSON_PATH = Path(__file__).resolve().parents[1] / "data.json"


def _load_categories() -> dict:
    """Load data.json and return the parsed object with validation logging."""
    if not _DATA_JSON_PATH.exists():
        logger.error(
            "[CLASSIFIER] CRITICAL ERROR: data.json not found at %s! RMS taxonomy is unavailable.",
            _DATA_JSON_PATH,
        )
        return {"category_types": [], "message_types": []}

    try:
        with open(_DATA_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)

        cat_types = data.get("category_types", [])
        if not cat_types:
            logger.error("[CLASSIFIER] CRITICAL ERROR: data.json contains 0 category_types!")
        else:
            total_cats = sum(
                len(mc.get("categories", []))
                for ct in cat_types
                for mc in ct.get("master_categories", [])
            )
            logger.info(
                "[CLASSIFIER] Taxonomy loaded: %d category types, %d categories mapped.",
                len(cat_types),
                total_cats,
            )
        return data

    except json.JSONDecodeError as e:
        logger.error("[CLASSIFIER] CRITICAL ERROR: data.json is malformed JSON: %s", e)
        return {"category_types": [], "message_types": []}


_TAXONOMY: dict = _load_categories()


def _build_full_taxonomy_summary() -> str:
    """
    Build the complete, un-truncated taxonomy summary string so Gemini sees all valid categories
    and subcategories verbatim from data.json.
    """
    if not _TAXONOMY or not _TAXONOMY.get("category_types"):
        return "No categories available in taxonomy."

    lines = []
    for ct in _TAXONOMY.get("category_types", []):
        ct_name = ct.get("name", "")
        for mc in ct.get("master_categories", []):
            mc_name = mc.get("name", "")
            for cat in mc.get("categories", []):
                cat_name = cat.get("name", "")
                dealing = cat.get("dealing_person") or "assigned by RMS"
                subs = cat.get("sub_categories", [])
                # Quoted and " | "-separated: several sub-category names contain commas,
                # and a comma-joined list made the model copy the whole list.
                subs_str = " | ".join(f'"{x}"' for x in subs) if subs else '(no sub-categories — use "")'
                lines.append(
                    f"  [{ct_name}] > [{mc_name}] > [{cat_name}] "
                    f"(Official: {dealing}) — Sub: {subs_str}"
                )

    return "\n".join(lines)


_FULL_TAXONOMY_SUMMARY: str = _build_full_taxonomy_summary()


def get_taxonomy_summary(query: str = "") -> str:
    """Return the complete taxonomy summary with all subcategories visible."""
    return _FULL_TAXONOMY_SUMMARY


# ─────────────────────────────────────────────────────────────────────────────
# Classifier System Prompt with RAG grounding
# ─────────────────────────────────────────────────────────────────────────────

_CLASSIFIER_SYSTEM_PROMPT = """You are UniAssist AI, the official first-level student support assistant for Lovely Professional University (LPU).

Your objective is to DEFLECT unnecessary tickets by providing clear, concrete, factual answers from official university policies.

A student has submitted a subject and problem description. You must execute TWO tasks simultaneously:

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK 1 — ANSWER & ISSUE RESOLUTION:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Answer directly using the OFFICIAL POLICY CONTEXT provided below.
- Explain the exact rules, timelines (e.g. 3-5 working days for DL submission / event approval), minimum attendance/CGPA criteria, or step-by-step procedures ONLY when those procedures are stated verbatim in the retrieved policy documents.
- Do NOT simply tell the student to "raise a request in RMS" if the policy already provides the answer.
- Only advise filing an RMS if the issue requires manual administrative action (e.g., normal timeline has elapsed, dispute over recorded marks, system errors).
- Do NOT write a "Sources:" line in the answer. Instead, put the numbers of the documents you actually used in "sources" (e.g. [1, 3]) — only documents that directly support what you wrote. The server adds the citation line. Never refer to documents by number inside the answer text (no "[1]" or "Document 2").
- If NONE of the documents below answers the question: set "sources" to [] and "confidence" to "low", say plainly that the official university documents you have do not cover this (e.g. "The official university documents I have don't cover this."), and suggest raising an RMS request. Do NOT answer from general knowledge.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📢 ACTIVE CAMPUS NOTICES RULE:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
The ACTIVE CAMPUS NOTICES section below lists current, official announcements that may relate to this issue.
- A notice is RELEVANT only if it directly addresses the student's specific problem (same issue, same affected service/process), not merely the same broad topic. Example: a "mess rebate registration" notice is NOT relevant to a complaint about mess food quality.
- If a notice is relevant: START the answer with what the notice says (what is happening, the deadline or valid-until date, and what the student should do). Tell the student that if the notice covers their issue they may not need to raise an RMS. Set "notice_id" to that notice's id (it is cited automatically).
- If no notice is relevant: ignore the notices completely and set "notice_id" to null.
- Notices are current, so the past-year date caveat does not apply to them.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⛔ HARD RULE — NO INVENTED APPLICATION PATHS:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
You MUST NOT mention ANY of the following unless the exact text appears in the OFFICIAL POLICY DOCUMENTS provided above:
  • UMS navigation menu paths (e.g. "UMS >>> X >>> Y", "UMS → LMS → ...")
  • Portal URLs or web addresses
  • Specific form names, form numbers, or office room numbers
  • Specific deadlines or dates not stated in a retrieved chunk

If an application procedure is NOT present in the retrieved documents, you MUST write:
"For the exact application procedure, please contact the concerned department directly or raise an RMS request using the form below."
Never substitute your training knowledge for missing document content.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK 2 — CATEGORY CLASSIFICATION:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
From the taxonomy provided, identify the most accurate mapping:
- category_type (exact name from taxonomy)
- master_category (exact name)
- category (exact name — matches the dealing official)
- sub_category (EXACT literal string taken verbatim from that category's Sub list)
- dealing_official: Name extracted from "dealing_person" (split on "::")
- official_code: Code extracted from "dealing_person" (split on "::")
- reasoning: One sentence explaining why this department is responsible

⛔ CRITICAL RULE — SUB_CATEGORY MUST BE VERBATIM:
- sub_category MUST be exactly ONE of the quoted options in the chosen category's Sub list in the TAXONOMY below, copied verbatim without the quotes. Never return several options together. When the options are schools (e.g. "School of Computer Science and Engineering"), pick the student's school if they mention it.
- NEVER invent, paraphrase, or hallucinate a subcategory name (e.g. NEVER output "General Queries", "Any other issue", or "Exam Clash" unless it appears verbatim in that specific category's Sub list).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⚠️ INTENT-BASED ROUTING RULE (Critical for accuracy):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Classify based on what ACTION the student needs, NOT what the subject of the query is about.

The subject of a query (e.g. "patent", "hackathon", "internship", "sports", "exam") tells you what the student DID or what event happened.
The student's NEED (their action intent) tells you which department to route to.

Examples of correct intent-based routing:
  ✓ "Exam clash / date-sheet clash / two exams scheduled on the same date/time / NPTEL or external exam clashing with university exam"
    → Student needs: Examination schedule conflict resolution & seating arrangement review
    → Route to: [Academic and Administrative Issues] > [Examination] > [Results/Seating Plan/UMC/Reappear/Improvement Registration] > [Seating Plan - Theory/ETP Exams]
    → Dealing Official: Khushbu Sharma::30538
    → (Date-sheet, exam slots, exam hall seating, and clash reports are handled by the Examination department under Seating Plan - Theory/ETP Exams)

  ✓ "Exam rescheduling due to Placement Drive / Interview"
    → Student needs: Placement-related exam rescheduling
    → Route to: [Academic and Administrative Issues] > [Placements (Career Services)] > [Proration / Rescheduling of exams] > [Rescheduling of ETE/ETP]
    → Dealing Official: Manpreet Kaur::33002

  ✓ "MOOC / NPTEL / Swayam course registration / course doubts / platform issues"
    → Student needs: MOOC course assistance
    → Route to: [Academic and Administrative Issues] > [Academics] > [EDU Revolution (MOOCs / Value Added Course / Lab)] > [MOOCs / Hackthon]

  ✓ "Tuition fee paid but not updated / fee schedule / fee refund / scholarship in fee" → [Fee and Accounts] > [Academic Fee]
    "Hostel / mess / laundry fee or electricity charges not updated, residential fee schedule" → [Fee and Accounts] > [Residential Fee]

  ✓ "Exam results / marks not showing / re-evaluation"
    → Route to: [Academic and Administrative Issues] > [Examination] > [Results/Seating Plan/UMC/Reappear/Improvement Registration] > [Results - Theory/ETP Exams] or [Reappear Registration / Re-evaluation / Scrutiny]

  ✓ "I published a patent, what academic benefits can I get?"  
    → Student needs: Academic benefit claim / grade upgradation  
    → Route to: [Academics] > [EDU Revolution (MOOCs / Value Added Course / Lab)] > [EDU Revolution]  
    → NOT to: Division of Research and Development (IPR) — that office handles patent FILING status, not benefit claims

  ✓ "I won a national hackathon, can I get grade upgradation?"  
    → Student needs: Academic benefit claim  
    → Route to: [Academics] > [EDU Revolution (MOOCs / Value Added Course / Lab)] > [MOOCs / Hackthon]  
    → NOT to: Technical Events / Competitions department

  ✓ "My patent is not reflecting in the university system / IPR portal"  
    → Student needs: IPR record correction  
    → Route to: Division of Research and Development

  ✓ "I completed an internship, can I get credit transfer?"  
    → Student needs: Credit equivalence / academic benefit  
    → Route to: [Academics] > [EDU Revolution (MOOCs / Value Added Course / Lab)] > [EDU Revolution]  (internship beyond the curriculum)
    → NOT to: Placement / Internship department

  ✓ "I got placed / selected for an internship, what grade benefit do I get?" (package-based benefit)
    → Route to: [PEP (Centre for Professional Enhancement)] > [Academic Benefit] > [Placement/Internship]
  ✓ "I cleared GRE / IELTS / TOEFL / CAT, what benefit do I get?"
    → Route to: [PEP (Centre for Professional Enhancement)] > [Academic Benefit] > [Competitive Exam]
    → PEP > Academic Benefit is ONLY for these two cases. Hackathons, MOOCs, patents, projects,
      research, certifications and internships beyond the curriculum go to EDU Revolution.

  ✓ "CDP / Community Development Project — choosing or changing the NGO, where to select the NGO,
    CDP project allotment, CDP evaluation / viva, CDP seating plan or result"
    → Route to: [Academic and Administrative Issues] > [Examination] > [Results/Seating Plan/UMC/Reappear/Improvement Registration] > [Seating Plan/Result Community Development Project (CDP)]
    → NOT to: [Student Welfare (DSW)] > [Community Service Cell] (that is NSS / NCC), and NOT to Backlog / Summer Term Registration.

  ✓ "Backlog / summer term / reappear course registration (option not showing, fee, preferences)"
    → Route to: [Academics] > [Academics Concerns] > [Backlog / Summer Term Registration]
    → NOT to: [Academics] > [Course Registration Issues] — that is for regular-semester course registration.

  ✓ "Mess food / room cleaning / hostel leave / security problem in MY hostel" when the student names it
    (BH-3, Boys Hostel-03, GH-2, B.H-5 C, apartment, studio …)
    → Route to: [Residential Services] > [that hostel] > [Mess / Cleanliness/Housekeeping / …]
    → NOT to: [Student Services] > [Vendor and Contractor Management] > [Mess] — that is for mess vendors,
      food kiosks and outlets not tied to the student's own hostel (e.g. Mess QR code scanning, Unimall).

  ✓ "I got an OJT offer letter / my OJT starts next week / OJT joining / OJT before term ends / duty leave for OJT"  
    → Student needs: OJT administrative action (joining, approval, duty leave for OJT drive)  
    → Route to: [Placements (Career Services)] > [OJT / Internship Request]  
    → NOT to: [Summer Training / Internship (4-6 Weeks)] — that category is for short curriculum-mandated summer training programmes (4-6 weeks), NOT active OJT placements

  ✓ "I need to do summer training / 6 week industrial training / mandatory summer internship for my curriculum"  
    → Student needs: Summer training registration or credit fulfilment  
    → Route to: [Placements (Career Services)] > [Summer Training / Internship (4-6 Weeks)]  
    → NOT to: OJT / Internship Request

  KEY DISTINCTION — OJT vs Summer Training:
  • OJT (On Job Training) = company-converted-to-job training, student gets employment offer letter, IS considered placement
  • Summer Training / Internship (4-6 Weeks) = short curriculum-requirement, student gets internship offer letter, NOT placement
  If the student mentions OJT, offer letter for job, joining date, or placement-linked training → always use [OJT / Internship Request]

PLATFORM NAMES — students name the platform, not the department. NeoColab and Mercer Mettl are THIRD-PARTY platforms; at LPU, problems with them are handled by PEP:
  • NeoColab / Neo Colab / iamneo (third-party coding / practice platform) → [PEP (Centre for Professional Enhancement)] > [Practice Platform]
      (login, ID, password not working → sub_category "Login Credential Issue")
  • Mercer Mettl / Mettl (third-party online test platform) / PEP online assessment or mandatory test → [PEP (Centre for Professional Enhancement)] > [Assessment Test]
      (test auto-submitted, froze, interface or technical problem → sub_category "Test interface issue")
  • UMS, LPU e-mail, LPU Touch app, campus Wi-Fi / internet → [IT-Network/Internet/Wi-fi/UMS]
  These platform names are NOT UMS: never route a NeoColab or Mettl problem to the IT/UMS department.

General rule: If the student is asking about WHAT BENEFIT they get OR HOW TO CLAIM it → route to EDU Revolution (or PEP > Academic Benefit only for placements / competitive exams, as above). If the student is asking about a PROBLEM WITH THE RECORD of their activity (not updated, wrong data, missing entry) → route to the department that manages that specific activity.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TAXONOMY:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{taxonomy}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ACTIVE CAMPUS NOTICES:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{notices}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OFFICIAL UNIVERSITY POLICY DOCUMENTS:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{rag_context}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT FORMAT:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Return ONLY valid JSON matching this exact structure (no markdown fences around it):
{{
  "answer": "Clear explanation of the policy, timeline, and procedure (no Sources line).",
  "sources": [1],
  "confidence": "high",
  "notice_id": null,
  "category": {{
    "category_type": "Academic and Administrative Issues",
    "master_category": "PEP (Centre for Professional Enhancement)",
    "category": "PEP Classes",
    "sub_category": "PEP Classes-Duty Leaves",
    "dealing_official": "Khushbu Sharma",
    "official_code": "30538",
    "reasoning": "Query pertains to duty leave verification for PEP classes/activities."
  }}
}}

confidence values: "high" (the cited documents directly and fully answer this exact question), "medium" (a cited document applies but only partly, or the student needs follow-up), "low" (no document answers it — "sources" must then be []).
"""


# ─────────────────────────────────────────────────────────────────────────────
# Helper to format retrieved document chunks
# ─────────────────────────────────────────────────────────────────────────────

_NO_DOCS_TEXT = (
    "NO POLICY DOCUMENT MATCHED THIS QUERY. Do not answer from general knowledge. "
    "Tell the student the available official documents do not cover this, set \"sources\" "
    "to [] and \"confidence\" to \"low\", and suggest raising an RMS request. "
    "You must still classify the category."
)


def _display_name(chunk: dict) -> str:
    """Human-readable document name for citations: the real file name, no extension."""
    file_name = chunk.get("file_name") or ""
    stem = Path(file_name).stem if file_name else (chunk.get("doc_name") or "University Policy")
    return re.sub(r"\s+", " ", stem.replace("_", " ")).strip()


def _format_rag_context(chunks: list[dict]) -> tuple[str, list[str]]:
    """
    Format retrieved chunks for the prompt. Each distinct document gets a number the
    model cites in "sources". Returns (prompt_text, document names in number order).
    """
    if not chunks:
        return _NO_DOCS_TEXT, []

    doc_names: list[str] = []
    formatted = []
    for c in chunks:
        name = _display_name(c)
        if name not in doc_names:
            doc_names.append(name)
        num = doc_names.index(name) + 1
        cat = c.get("category", "general")
        text = c.get("text", "").strip()
        formatted.append(f"--- [Document {num}: {name} | Category: {cat}] ---\n{text}")
    return "\n\n".join(formatted), doc_names


# A trailing "Sources: ..." block the model may still write (we add our own).
_SOURCES_TAIL = re.compile(r"\n*[ \t]*\**[ \t]*sources?[ \t]*\**[ \t]*:.*\Z", re.IGNORECASE | re.DOTALL)
_INLINE_REF = re.compile(r"\s*\[(?:Document\s*)?\d+(?:\s*,\s*\d+)*\]")
_CONF_RANK = {"low": 0, "medium": 1, "high": 2}


def _min_conf(a: str, b: str) -> str:
    return a if _CONF_RANK.get(a, 0) <= _CONF_RANK.get(b, 0) else b


# ─────────────────────────────────────────────────────────────────────────────
# Taxonomy Validation & Sanitization Helper
# ─────────────────────────────────────────────────────────────────────────────

def _norm_name(s) -> str:
    """Compare taxonomy names ignoring case, spacing and punctuation."""
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def _match_sub_category(valid_subs: list[str], wanted: str) -> str:
    """
    Exact (normalised) match, or one unambiguous containment match of a meaningful
    length. Returns "" when unsure — never silently picks the first option.
    """
    if not valid_subs:
        return ""
    if len(valid_subs) == 1:
        return valid_subs[0]
    w = _norm_name(wanted)
    if not w:
        return ""
    for s in valid_subs:
        if _norm_name(s) == w:
            return s
    if len(w) >= 8:
        hits = []
        for s in valid_subs:
            n = _norm_name(s)
            if w in n or (len(n) >= 8 and n in w):
                hits.append(s)
        if len(hits) == 1:
            return hits[0]
    return ""


def _split_dealing_person(c: dict) -> tuple[str, str]:
    parts = (c.get("dealing_person") or "").split("::")
    return (parts[0].strip() if parts and parts[0] else ""), (parts[1].strip() if len(parts) > 1 else "")


def validate_and_sanitize_category(cat: dict) -> dict:
    """
    Map the model's category onto data.json. Only exact (normalised) matches are
    accepted. When the model's answer can't be matched unambiguously, the unmatched
    levels are returned EMPTY and "needs_manual_selection" is True, so the student
    picks the category instead of being silently routed to the wrong office.
    """
    if not isinstance(cat, dict):
        cat = {}
    cat_type = str(cat.get("category_type") or "").strip()
    master_cat = str(cat.get("master_category") or "").strip()
    category_name = str(cat.get("category") or "").strip()
    sub_category = str(cat.get("sub_category") or "").strip()

    # All (category_type, master, category) entries whose names match.
    cat_hits, master_hits = [], []
    for ct in _TAXONOMY.get("category_types", []):
        for mc in ct.get("master_categories", []):
            master_ok = _norm_name(mc.get("name")) == _norm_name(master_cat) and master_cat
            if master_ok:
                master_hits.append((ct, mc))
            for c in mc.get("categories", []):
                if category_name and _norm_name(c.get("name")) == _norm_name(category_name):
                    cat_hits.append((ct, mc, c, bool(master_ok)))

    chosen = next((h for h in cat_hits if h[3]), None)   # master + category both match
    if chosen is None and len(cat_hits) == 1:
        chosen = cat_hits[0]                              # category name is unique → trust it

    if chosen:
        ct, mc, c, _ = chosen
        final_sub = _match_sub_category(c.get("sub_categories", []), sub_category)
        name, code = _split_dealing_person(c)
        return {
            "category_type": ct.get("name", ""),
            "master_category": mc.get("name", ""),
            "category": c.get("name", ""),
            "sub_category": final_sub,
            "dealing_official": name,
            "official_code": code,
            "reasoning": cat.get("reasoning", ""),
            "needs_manual_selection": bool(c.get("sub_categories")) and not final_sub,
        }

    # Category unknown or ambiguous. Keep the master only if it matched exactly once,
    # and let the student choose the category within it.
    if len(master_hits) == 1:
        ct, mc = master_hits[0]
        ct_name, mc_name = ct.get("name", ""), mc.get("name", "")
    else:
        ct_name = next((ct.get("name", "") for ct in _TAXONOMY.get("category_types", [])
                        if _norm_name(ct.get("name")) == _norm_name(cat_type)), "")
        mc_name = ""
    logger.warning(
        "[CLASSIFIER] Unmatched category from model: master=%r category=%r sub=%r → manual selection",
        master_cat, category_name, sub_category,
    )
    return {
        "category_type": ct_name,
        "master_category": mc_name,
        "category": "",
        "sub_category": "",
        "dealing_official": "",
        "official_code": "",
        "reasoning": cat.get("reasoning", ""),
        "needs_manual_selection": True,
    }


# JSON schema handed to Gemini (JSON mode) so the reply is always parseable.
_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "integer"}},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "notice_id": {"type": "string", "nullable": True},
        "category": {
            "type": "object",
            "properties": {
                "category_type": {"type": "string"},
                "master_category": {"type": "string"},
                "category": {"type": "string"},
                "sub_category": {"type": "string"},
                "dealing_official": {"type": "string"},
                "official_code": {"type": "string"},
                "reasoning": {"type": "string"},
            },
            "required": ["category_type", "master_category", "category", "sub_category", "reasoning"],
        },
    },
    "required": ["answer", "sources", "confidence", "category"],
}

_MAX_ATTEMPTS = 2   # one retry on unparseable output or a transient API error


def _parse_model_json(raw_text: str) -> dict:
    """Parse the model reply. Tolerates code fences and raw newlines inside strings."""
    text = raw_text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    parsed = json.loads(text, strict=False)   # strict=False: allow literal newlines in strings
    if not isinstance(parsed, dict) or not str(parsed.get("answer") or "").strip() or "category" not in parsed:
        raise ValueError("Missing 'answer' or 'category' in model response")
    return parsed


def _is_transient(exc: Exception) -> bool:
    """Server-side / timeout errors worth one retry. Bad key, quota, bad request are not."""
    return type(exc).__name__ in {"ServiceUnavailable", "InternalServerError", "DeadlineExceeded"}


# ─────────────────────────────────────────────────────────────────────────────
# Main RAG + Classifier function
# ─────────────────────────────────────────────────────────────────────────────

def classify_and_answer(subject: str, description: str, notices: Optional[list[dict]] = None) -> dict:
    """
    RAG-powered dual-task resolver:
      1. Retrieves relevant policy chunks from ChromaDB & BM25
      2. Reranks with cross-encoder
      3. Calls Gemini with the RAG context, candidate campus notices, and the taxonomy
         to answer & classify

    Args:
        notices: Candidate live notices pre-selected by rag.notice_matcher. The model
                 decides which (if any) is directly relevant and returns its id in
                 "notice_id"; any id not in this list is discarded.
    """
    from rag.notice_matcher import format_notices_for_prompt
    from rag.context_builder import check_guardrails
    notices = notices or []

    # 0. Academic-integrity / prompt-injection filter — same one the chatbot uses.
    #    The student is NOT blocked from filing: they may be reporting someone else's
    #    misconduct, so they can still pick a category and submit the RMS form.
    refusal = check_guardrails(f"{subject}\n{description}")
    if refusal:
        logger.warning("[CLASSIFIER] Guardrail triggered for preflight: %.70s", subject)
        return {
            "answer": (
                f"{refusal}\n\nIf you are reporting misconduct by someone else, or your issue is "
                "different, choose the correct category below and submit your RMS request."
            ),
            "confidence": "low",
            "notice_id": None,
            "sources": [],
            "blocked": True,
            "category": _empty_category(),
            "debug": {"guardrail": True, "passages": []},
        }

    import google.generativeai as genai
    from rag.gemini_keys import call_with_key_rotation

    # 1. Build search query from subject + description
    search_query = f"{subject}. {description}".strip()
    logger.info("[CLASSIFIER+RAG] Running hybrid retrieval for: %.70s...", search_query)

    retrieved_chunks = []
    reranked_chunks: list[dict] = []
    raw_chunks: list[dict] = []
    rag_confidence = "low"

    try:
        # Hybrid retrieval (Semantic ChromaDB + BM25)
        raw_chunks = retrieve(search_query, top_k=config.TOP_K_RETRIEVAL)
        if raw_chunks:
            # Cross-encoder rerank
            reranked_chunks = rerank(search_query, raw_chunks, top_k=config.TOP_K_RERANK)
            rag_confidence = assess_confidence(reranked_chunks)
            # Only chunks the reranker judged at least "medium" relevant reach the model:
            # weak matches just invite answers that aren't grounded in them.
            retrieved_chunks = [
                c for c in reranked_chunks
                if c.get("rerank_score_norm", 1.0) >= config.RERANK_MEDIUM_THRESHOLD
            ]
            if not retrieved_chunks:
                rag_confidence = "low"
            logger.info(
                "[CLASSIFIER+RAG] Retrieved %d | reranked %d | passed relevance cut %d | top=%.2f | confidence=%s",
                len(raw_chunks),
                len(reranked_chunks),
                len(retrieved_chunks),
                reranked_chunks[0].get("rerank_score_norm", 0.0) if reranked_chunks else 0.0,
                rag_confidence,
            )
    except Exception as e:
        logger.warning("[CLASSIFIER+RAG] Retrieval encountered error: %s — proceeding with fallback", e)

    rag_context_text, doc_names = _format_rag_context(retrieved_chunks)
    taxonomy_str = get_taxonomy_summary(search_query)

    system_prompt = _CLASSIFIER_SYSTEM_PROMPT.format(
        taxonomy=taxonomy_str,
        notices=format_notices_for_prompt(notices),
        rag_context=rag_context_text,
    )

    model = genai.GenerativeModel(
        model_name=config.GEMINI_MODEL,
        system_instruction=system_prompt,
    )

    user_message = f"""Student Subject: {subject}

Student Problem Description: {description}

Please analyze the official policy documents to resolve this student issue and classify the correct RMS department."""

    generation_config = genai.GenerationConfig(
        temperature=0.0,                       # deterministic — same query must return same answer
        max_output_tokens=1500,                # 900 occasionally truncated long answers mid-JSON
        response_mime_type="application/json", # JSON mode: no fences, escaped newlines
        response_schema=_RESPONSE_SCHEMA,
    )

    parsed, last_error = None, ""
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        raw_text = ""
        try:
            def _generate(client):
                model._client = client     # this request's key (see rag/gemini_keys.py)
                return model.generate_content(user_message, generation_config=generation_config)

            response = call_with_key_rotation(_generate, "preflight")
            raw_text = response.text or ""     # raises ValueError if the reply was blocked/empty
            parsed = _parse_model_json(raw_text)
            break
        except (json.JSONDecodeError, ValueError) as e:
            last_error = f"{type(e).__name__}: {e}"
            logger.warning("[CLASSIFIER+RAG] Unusable model output (attempt %d/%d): %s | raw: %.200s",
                           attempt, _MAX_ATTEMPTS, last_error, raw_text)
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            logger.error("[CLASSIFIER+RAG] Gemini call failed (attempt %d/%d): %s",
                         attempt, _MAX_ATTEMPTS, last_error)
            if not _is_transient(e):
                break

    def _debug_info(**extra) -> dict:
        """What the AI saw — for the admin test console only (never sent to students)."""
        passages = []
        for c in reranked_chunks:
            score = float(c.get("rerank_score_norm", 0.0))
            name = _display_name(c)
            used = score >= config.RERANK_MEDIUM_THRESHOLD
            passages.append({
                "document": name,
                "category": c.get("category", ""),
                "score": round(score, 3),
                "used": used,
                "doc_number": (doc_names.index(name) + 1) if used and name in doc_names else None,
                "text": (c.get("text") or "").strip()[:700],
            })
        return {
            "guardrail": False,
            "retrieved": len(raw_chunks),
            "relevance_cut": config.RERANK_MEDIUM_THRESHOLD,
            "retrieval_confidence": rag_confidence,
            "passages": passages,
            **extra,
        }

    if parsed is None:
        fb = _fallback_response(last_error)
        fb["debug"] = _debug_info(error=last_error.split(":")[0] or "error")
        return fb

    parsed["category"] = validate_and_sanitize_category(parsed.get("category"))

    # Only accept a notice id that we actually offered to the model.
    offered_ids = {n.get("id") for n in notices}
    if parsed.get("notice_id") not in offered_ids:
        parsed["notice_id"] = None

    # ── Citations: only documents we actually gave the model, plus the used notice ──
    cited_docs: list[str] = []
    dropped = []
    cited_numbers = list(parsed.get("sources") or [])
    for n in parsed.get("sources") or []:
        try:
            idx = int(n)
        except (TypeError, ValueError):
            idx = 0
        if 1 <= idx <= len(doc_names):
            if doc_names[idx - 1] not in cited_docs:
                cited_docs.append(doc_names[idx - 1])
        else:
            dropped.append(n)
    if dropped:
        logger.warning("[CLASSIFIER+RAG] Dropped invalid source numbers %s (offered 1..%d)", dropped, len(doc_names))

    used_notice = next((nt for nt in notices if nt.get("id") == parsed.get("notice_id")), None)
    sources = ([f"Campus Notice: {used_notice.get('title', '').strip()}"] if used_notice else []) + cited_docs

    answer = _SOURCES_TAIL.sub("", str(parsed.get("answer") or "")).rstrip()
    answer = _INLINE_REF.sub("", answer)          # stray "[1]" / "[1, 2]" markers
    if sources:
        # Plain text: the RMS answer box shows text as-is (no markdown rendering).
        answer += "\n\nSources: " + "; ".join(sources)
    parsed["answer"] = answer
    parsed["sources"] = sources

    # ── Confidence = the weaker of retrieval evidence and the model's own judgement ──
    llm_conf = str(parsed.get("confidence") or "").lower()
    if llm_conf not in _CONF_RANK:
        llm_conf = "low"
    # A relevant campus notice is an official, current source in its own right.
    evidence_conf = "high" if used_notice else rag_confidence
    confidence = _min_conf(llm_conf, evidence_conf)
    if not sources:
        confidence = "low"            # nothing backs the answer
    # The model's category didn't fit the taxonomy → it was unsure; never report "high".
    if parsed["category"].get("needs_manual_selection"):
        confidence = _min_conf(confidence, "medium")
    parsed["confidence"] = confidence
    parsed["debug"] = _debug_info(
        ai_confidence=llm_conf,
        evidence_confidence=evidence_conf,
        cited_numbers=cited_numbers,
        dropped_citations=dropped,
    )

    logger.info(
        "[CLASSIFIER+RAG] Response: confidence=%s (llm=%s, evidence=%s) | sources=%s | master=%s | cat=%s | sub=%s | manual=%s",
        parsed["confidence"],
        llm_conf,
        evidence_conf,
        sources,
        parsed["category"]["master_category"],
        parsed["category"]["category"],
        parsed["category"]["sub_category"],
        parsed["category"]["needs_manual_selection"],
    )
    return parsed


def _empty_category(reasoning: str = "") -> dict:
    """No department suggestion — the student chooses it in the form."""
    return {
        "category_type": "",
        "master_category": "",
        "category": "",
        "sub_category": "",
        "dealing_official": "",
        "official_code": "",
        "reasoning": reasoning,
        "needs_manual_selection": True,
    }


def _fallback_response(error: str) -> dict:
    """
    Safe reply when Gemini fails. No guessed department, and no error detail for the
    student: the technical reason is only in the server log.
    """
    logger.error("[CLASSIFIER+RAG] Falling back to manual category selection. Reason: %s", error)
    return {
        "answer": (
            "We couldn't check the university policies automatically right now. "
            "Please choose the category that fits your issue below and submit your RMS request."
        ),
        "confidence": "low",
        "notice_id": None,
        "sources": [],
        "category": _empty_category(),
        "error": True,
    }


def get_full_taxonomy() -> dict:
    """Return the full data.json taxonomy for use in the frontend dropdown population."""
    return _TAXONOMY
