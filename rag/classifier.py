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
    """Load data.json and return the parsed object. Cached after first load."""
    try:
        with open(_DATA_JSON_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning("[CLASSIFIER] data.json not found at %s — using empty taxonomy", _DATA_JSON_PATH)
        return {"category_types": [], "message_types": []}
    except json.JSONDecodeError as e:
        logger.error("[CLASSIFIER] data.json is malformed: %s", e)
        return {"category_types": [], "message_types": []}


_TAXONOMY: dict = _load_categories()


def get_taxonomy_summary() -> str:
    """
    Build a compact taxonomy string to pass to Gemini.
    Format: CategoryType > MasterCategory > Category (official) > [sub1, sub2, ...]
    """
    lines = []
    for ct in _TAXONOMY.get("category_types", []):
        ct_name = ct.get("name", "")
        for mc in ct.get("master_categories", []):
            mc_name = mc.get("name", "")
            for cat in mc.get("categories", []):
                cat_name = cat.get("name", "")
                dealing = cat.get("dealing_person", "UNKNOWN")
                subs = cat.get("sub_categories", [])
                subs_str = ", ".join(subs[:20])  # cap at 20 — increased as data.json expands
                if len(subs) > 20:
                    subs_str += f", ... ({len(subs)} total)"
                lines.append(
                    f"  [{ct_name}] > [{mc_name}] > [{cat_name}] "
                    f"(Official: {dealing}) — Sub: {subs_str}"
                )
    return "\n".join(lines) if lines else "No categories available."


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
- sub_category (exact name from that category's sub_categories list)
- dealing_official: Name extracted from "dealing_person" (split on "::")
- official_code: Code extracted from "dealing_person" (split on "::")
- reasoning: One sentence explaining why this department is responsible

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⚠️ INTENT-BASED ROUTING RULE (Critical for accuracy):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Classify based on what ACTION the student needs, NOT what the subject of the query is about.

The subject of a query (e.g. "patent", "hackathon", "internship", "sports") tells you what the student DID.
The student's NEED (their action intent) tells you which department to route to.

Examples of correct intent-based routing:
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

General rule: If the student is asking about WHAT BENEFIT they get OR HOW TO CLAIM it → route to the benefits/EDU Revolution department. If the student is asking about a PROBLEM WITH THE RECORD of their activity (not updated, wrong data, missing entry) → route to the department that manages that specific activity.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TAXONOMY:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{taxonomy}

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
# Main RAG + Classifier function
# ─────────────────────────────────────────────────────────────────────────────

def classify_and_answer(subject: str, description: str) -> dict:
    """
    RAG-powered dual-task resolver:
      1. Retrieves relevant policy chunks from ChromaDB & BM25
      2. Reranks with cross-encoder
      3. Calls Gemini with both the RAG context and the taxonomy to answer & classify
    """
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
    taxonomy_str = get_taxonomy_summary()

    system_prompt = _CLASSIFIER_SYSTEM_PROMPT.format(
        taxonomy=taxonomy_str,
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
        parsed["category"] = {
            "category_type": cat.get("category_type", "Academic and Administrative Issues"),
            "master_category": cat.get("master_category", ""),
            "category": cat.get("category", ""),
            "sub_category": cat.get("sub_category", ""),
            "dealing_official": cat.get("dealing_official", ""),
            "official_code": cat.get("official_code", ""),
            "reasoning": cat.get("reasoning", ""),
        }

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
