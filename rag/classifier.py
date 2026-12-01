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
                dealing = cat.get("dealing_person", "UNKNOWN")
                subs = cat.get("sub_categories", [])
                subs_str = ", ".join(subs)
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
- Always end your answer with a **Sources:** citation line mentioning the relevant policy document(s).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📢 ACTIVE CAMPUS NOTICES RULE:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
The ACTIVE CAMPUS NOTICES section below lists current, official announcements that may relate to this issue.
- A notice is RELEVANT only if it directly addresses the student's specific problem (same issue, same affected service/process), not merely the same broad topic. Example: a "mess rebate registration" notice is NOT relevant to a complaint about mess food quality.
- If a notice is relevant: START the answer with what the notice says (what is happening, the deadline or valid-until date, and what the student should do). Tell the student that if the notice covers their issue they may not need to raise an RMS. Cite it in Sources as "Campus Notice: <notice title>". Set "notice_id" to that notice's id.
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
- sub_category MUST be an EXACT literal string taken verbatim from the chosen category's Sub list in the TAXONOMY below.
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
    → Route to: [Academic and Administrative Issues] > [Examination] > [Examination] > [Seating Plan - Theory/ETP Exams]
    → Dealing Official: Khushbu Sharma::30538
    → (Date-sheet, exam slots, exam hall seating, and clash reports are handled by the Examination department under Seating Plan - Theory/ETP Exams)

  ✓ "Exam rescheduling due to Placement Drive / Interview"
    → Student needs: Placement-related exam rescheduling
    → Route to: [Academic and Administrative Issues] > [Placements (Career Services)] > [Proration / Rescheduling of exams] > [Rescheduling of ETE/ETP]
    → Dealing Official: Manpreet Kaur::33002

  ✓ "MOOC / NPTEL / Swayam course registration / course doubts / platform issues"
    → Student needs: MOOC course assistance
    → Route to: [Academic and Administrative Issues] > [Academics] > [EDU Revolution (MOOCs / Value Added Course / Lab)] > [MOOCs / Hackthon]
    → Dealing Official: Dr. Shivani Lalotra::26022

  ✓ "Exam results / marks not showing / re-evaluation"
    → Route to: [Academic and Administrative Issues] > [Examination] > [Examination] > [Results - Theory/ETP Exams] or [Reappear Registration / Re-evaluation / Scrutiny]

  ✓ "I published a patent, what academic benefits can I get?"  
    → Student needs: Academic benefit claim / grade upgradation  
    → Route to: Academic Benefits / EDU Revolution department  
    → NOT to: Division of Research and Development (IPR) — that office handles patent FILING status, not benefit claims

  ✓ "I won a national hackathon, can I get grade upgradation?"  
    → Student needs: Academic benefit claim  
    → Route to: Academic Benefits / Grade Upgradation department  
    → NOT to: Technical Events / Competitions department

  ✓ "My patent is not reflecting in the university system / IPR portal"  
    → Student needs: IPR record correction  
    → Route to: Division of Research and Development

  ✓ "I completed an internship, can I get credit transfer?"  
    → Student needs: Credit equivalence / academic benefit  
    → Route to: Academic Benefits / EDU Revolution  
    → NOT to: Placement / Internship department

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

General rule: If the student is asking about WHAT BENEFIT they get OR HOW TO CLAIM it → route to the benefits/EDU Revolution department. If the student is asking about a PROBLEM WITH THE RECORD of their activity (not updated, wrong data, missing entry) → route to the department that manages that specific activity.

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
  "answer": "Clear explanation of the policy, timeline, and procedure.\\n\\n**Sources:** Official Policy Name, Section X.X",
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

confidence values: "high" (answer fully covered in policies), "medium" (general policy applies but student may need follow-up), "low" (uncovered query, student must file RMS).
"""


# ─────────────────────────────────────────────────────────────────────────────
# Helper to format retrieved document chunks
# ─────────────────────────────────────────────────────────────────────────────

def _format_rag_context(chunks: list[dict]) -> str:
    """Format retrieved document chunks into clean text with document metadata."""
    if not chunks:
        return "No specific policy document chunks retrieved. Rely on standard university guidelines."

    formatted = []
    for i, c in enumerate(chunks, 1):
        doc_name = c.get("doc_name", "University Policy")
        cat = c.get("category", "General")
        text = c.get("text", "").strip()
        formatted.append(f"--- [Document: {doc_name} | Category: {cat}] ---\n{text}")
    return "\n\n".join(formatted)


# ─────────────────────────────────────────────────────────────────────────────
# Taxonomy Validation & Sanitization Helper
# ─────────────────────────────────────────────────────────────────────────────

def validate_and_sanitize_category(cat: dict) -> dict:
    """
    Validate that the category mapping strictly conforms to data.json taxonomy.
    Guarantees sub_category is a valid, existing option so the frontend select dropdown binds correctly.
    """
    cat_type = cat.get("category_type", "").strip()
    master_cat = cat.get("master_category", "").strip()
    category_name = cat.get("category", "").strip()
    sub_category = cat.get("sub_category", "").strip()

    matched_cat = None
    matched_mc_name = master_cat
    matched_ct_name = cat_type

    # 1. Locate category in taxonomy
    for ct in _TAXONOMY.get("category_types", []):
        for mc in ct.get("master_categories", []):
            if mc.get("name", "").lower() == master_cat.lower():
                for c in mc.get("categories", []):
                    if c.get("name", "").lower() == category_name.lower():
                        matched_cat = c
                        matched_mc_name = mc.get("name", "")
                        matched_ct_name = ct.get("name", "")
                        break
            if matched_cat:
                break
        if matched_cat:
            break

    # If exact master+cat didn't match, search by category name across all masters
    if not matched_cat:
        for ct in _TAXONOMY.get("category_types", []):
            for mc in ct.get("master_categories", []):
                for c in mc.get("categories", []):
                    if c.get("name", "").lower() == category_name.lower():
                        matched_cat = c
                        matched_mc_name = mc.get("name", "")
                        matched_ct_name = ct.get("name", "")
                        break
                if matched_cat:
                    break
            if matched_cat:
                break

    # If still not found, search by master category
    if not matched_cat:
        for ct in _TAXONOMY.get("category_types", []):
            for mc in ct.get("master_categories", []):
                if mc.get("name", "").lower() == master_cat.lower() and mc.get("categories"):
                    matched_cat = mc["categories"][0]
                    matched_mc_name = mc.get("name", "")
                    matched_ct_name = ct.get("name", "")
                    break
            if matched_cat:
                break

    # Ultimate fallback if nothing matched
    if not matched_cat:
        first_ct = _TAXONOMY.get("category_types", [{}])[0]
        first_mc = first_ct.get("master_categories", [{}])[0]
        matched_ct_name = first_ct.get("name", "Academic and Administrative Issues")
        matched_mc_name = first_mc.get("name", "Academics")
        matched_cat = first_mc.get("categories", [{}])[0]

    valid_subs = matched_cat.get("sub_categories", [])
    final_sub = ""

    # Verify subcategory match (exact case-insensitive)
    for s in valid_subs:
        if s.lower() == sub_category.lower():
            final_sub = s
            break

    # Check partial / substring match
    if not final_sub and sub_category:
        for s in valid_subs:
            if sub_category.lower() in s.lower() or s.lower() in sub_category.lower():
                final_sub = s
                break

    # If still not found or hallucinated (like "General Queries"), choose the first valid subcategory
    if not final_sub and valid_subs:
        final_sub = valid_subs[0]

    dp = matched_cat.get("dealing_person", "")
    parts = dp.split("::")
    official_name = parts[0] if parts else cat.get("dealing_official", "")
    official_code = parts[1] if len(parts) > 1 else cat.get("official_code", "")

    return {
        "category_type": matched_ct_name,
        "master_category": matched_mc_name,
        "category": matched_cat.get("name", category_name),
        "sub_category": final_sub,
        "dealing_official": official_name,
        "official_code": official_code,
        "reasoning": cat.get("reasoning", "")
    }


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
    notices = notices or []
    import google.generativeai as genai
    genai.configure(api_key=config.GEMINI_API_KEY)  # idempotent — safe to call multiple times

    # 1. Build search query from subject + description
    search_query = f"{subject}. {description}".strip()
    logger.info("[CLASSIFIER+RAG] Running hybrid retrieval for: %.70s...", search_query)

    retrieved_chunks = []
    rag_confidence = "medium"

    try:
        # Hybrid retrieval (Semantic ChromaDB + BM25)
        raw_chunks = retrieve(search_query, top_k=config.TOP_K_RETRIEVAL)
        if raw_chunks:
            # Cross-encoder rerank
            reranked_chunks = rerank(search_query, raw_chunks, top_k=config.TOP_K_RERANK)
            rag_confidence = assess_confidence(reranked_chunks)
            retrieved_chunks = reranked_chunks
            logger.info(
                "[CLASSIFIER+RAG] Retrieved %d chunks | Reranked top %d | Confidence: %s",
                len(raw_chunks),
                len(retrieved_chunks),
                rag_confidence,
            )
    except Exception as e:
        logger.warning("[CLASSIFIER+RAG] Retrieval encountered error: %s — proceeding with fallback", e)

    rag_context_text = _format_rag_context(retrieved_chunks)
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

    try:
        response = model.generate_content(
            user_message,
            generation_config=genai.GenerationConfig(
                temperature=0.0,           # deterministic — same query must return same answer
                max_output_tokens=900,
            ),
        )
        raw_text = response.text.strip()

        # Clean markdown code fences if present
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
        raw_text = re.sub(r"\s*```$", "", raw_text)

        parsed = json.loads(raw_text)

        # Validate structure
        if "answer" not in parsed or "category" not in parsed:
            raise ValueError("Missing 'answer' or 'category' in LLM response")

        cat = parsed.get("category", {})
        parsed["category"] = validate_and_sanitize_category(cat)

        # Only accept a notice id that we actually offered to the model.
        offered_ids = {n.get("id") for n in notices}
        if parsed.get("notice_id") not in offered_ids:
            parsed["notice_id"] = None

        # Trust RAG confidence if high
        if rag_confidence == "high" and parsed.get("confidence") != "low":
            parsed["confidence"] = "high"
        else:
            parsed["confidence"] = parsed.get("confidence", rag_confidence)

        logger.info(
            "[CLASSIFIER+RAG] Response generated: confidence=%s | master=%s | cat=%s",
            parsed["confidence"],
            parsed["category"]["master_category"],
            parsed["category"]["category"],
        )
        return parsed

    except json.JSONDecodeError as e:
        logger.error("[CLASSIFIER+RAG] JSON parse error: %s | raw: %s", e, raw_text[:200])
        return _fallback_response(subject, description, f"JSON parse error: {e}")
    except Exception as e:
        logger.error("[CLASSIFIER+RAG] Gemini call failed: %s", e)
        return _fallback_response(subject, description, str(e))


def _fallback_response(subject: str, description: str, error: str) -> dict:
    """Return a safe fallback when Gemini fails."""
    return {
        "answer": (
            "We were unable to process your query automatically at this time. "
            "Please proceed to fill in the RMS form below to submit your request "
            "to the concerned department."
        ),
        "confidence": "low",
        "notice_id": None,
        "category": {
            "category_type": "Academic and Administrative Issues",
            "master_category": "Academics",
            "category": "Academics",
            "sub_category": "Student Attendance",
            "dealing_official": "Khushbu Sharma",
            "official_code": "30538",
            "reasoning": f"Auto-classification fallback: {error}",
        },
        "raw_response": "",
        "error": error,
    }


def get_full_taxonomy() -> dict:
    """Return the full data.json taxonomy for use in the frontend dropdown population."""
    return _TAXONOMY
