"""
rag/llm.py

Agentic Tool-Calling RAG integration for generating verified student answers.

Architecture:
  - Exposes `search_university_documents(query: str)` as a native Gemini Tool.
  - Gemini decides autonomously when and how to search the university documentation.
  - Multi-turn conversational pronouns ('these things', 'without winning', 'what about that')
    are resolved naturally by Gemini reading the chat history.
  - Chitchat and greetings (e.g. 'hello', 'who are you') are answered directly without database overhead.
  - The tool itself is powered by our full hybrid engine:
      ChromaDB Semantic Search + BM25 Keyword Search -> RRF Merge -> Cross-Encoder Reranker.
  - Confidence assessment and mandatory citation rules remain strictly enforced.
"""

import logging
import re
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from rag.retriever import retrieve
from rag.reranker import rerank, assess_confidence
from rag.context_builder import SYSTEM_PROMPT, ESCALATION_MESSAGE, check_guardrails
from rag.query_processor import generate_step_back_query

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Request-scoped state for tracking tool execution per ask() call (Thread-safe)
# ─────────────────────────────────────────────────────────────────────────────
class _SearchTracker:
    def __init__(self):
        self.chunks_used: list[dict] = []
        self.last_confidence: str = "low"
        self.queries_run: list[str] = []
        self.notice_block: str = ""      # matched live campus notices for this turn
        self.notices_sent: bool = False  # notices are attached to the first search result only

    def reset(self):
        self.chunks_used.clear()
        self.last_confidence = "low"
        self.queries_run.clear()


# ContextVar ensures 100% thread-safe isolation across concurrent async/threaded requests
_current_tracker: ContextVar[Optional[_SearchTracker]] = ContextVar("current_tracker", default=None)


def search_university_documents(query: str) -> str:
    """
    Search official university regulations, policies, academic guidelines, attendance rules,
    examination bylaws, and student welfare documentation for verified information.

    SEARCH STRATEGY:
    Always search for the GOVERNING POLICY CATEGORY or institutional rules, not the student's
    specific external program names, personal ranks, or proper nouns.
    Examples:
    - "Google Big Code top 1500" -> search "technical competition hackathon participation position academic benefit"
    - "MLSS summer school shortlisted" -> search "skill development workshop short term training attendance benefit duty leave RPL"
    - "6.8 CGPA semester abroad" -> search "semester abroad CGPA eligibility criteria backlog"

    If the first search returns insufficient or borderline results, you can call this tool again
    with broader category terms (up to 3 searches per turn).

    Args:
        query: The policy category and keywords to search for in university documentation.

    Returns:
        Formatted excerpts and policy guidelines from official university documents.
    """
    query_clean = query.strip()
    if not query_clean:
        return "No search query provided."

    tracker = _current_tracker.get()
    if tracker is None:
        tracker = _SearchTracker()
        _current_tracker.set(tracker)

    if len(tracker.queries_run) >= 3:
        return "Maximum search limit reached for this question. Synthesize the final answer using the excerpts already retrieved above."

    tracker.queries_run.append(query_clean)
    logger.info("[TOOL] Searching university documents for: '%s'", query_clean)

    # Step 1: Hybrid BM25 + Semantic Dual-Path Retrieval
    raw_chunks = retrieve(
        query_clean,
        top_k=config.TOP_K_RETRIEVAL,
    )

    # Corrective RAG (CRAG) Fallback:
    # If initial retrieval returns 0 chunks, strip conversational words and try a core token search
    if not raw_chunks:
        simplified = re.sub(r"\b(can|could|would|please|tell|me|about|what|is|are|the|for|how|to|in)\b", " ", query_clean, flags=re.IGNORECASE)
        simplified = " ".join(simplified.split())
        if simplified and simplified.lower() != query_clean.lower():
            logger.info("[CRAG] Attempting corrective search with simplified query: '%s'", simplified)
            raw_chunks = retrieve(simplified, top_k=config.TOP_K_RETRIEVAL)

    # Live campus notices matched to the student's message (computed once in ask()).
    notice_prefix = ""
    if tracker.notice_block and not tracker.notices_sent:
        tracker.notices_sent = True
        notice_prefix = (
            "ACTIVE CAMPUS NOTICES (current official announcements; use only if one directly "
            "addresses the student's issue):\n\n" + tracker.notice_block + "\n\n=====\n\n"
        )

    if not raw_chunks:
        tracker.last_confidence = "low"
        return notice_prefix + "No relevant university documents found for this specific search query."

    # Step 2: Cross-Encoder Reranking with Step-Back alignment
    step_back = generate_step_back_query(query_clean)
    ranked_chunks = rerank(query_clean, raw_chunks, top_k=config.TOP_K_RERANK, step_back_query=step_back)
    tracker.chunks_used.extend(ranked_chunks)

    # Step 3: Assess Confidence
    confidence = assess_confidence(ranked_chunks)
    tracker.last_confidence = confidence


    # Step 4: Format chunks for Gemini
    formatted_parts = []
    for i, chunk in enumerate(ranked_chunks, 1):
        year_tag = f" ({chunk['academic_year']})" if chunk.get("academic_year") else ""
        header = f"[Document {i}: {chunk['doc_name']}{year_tag} | Category: {chunk.get('category', 'general')}]"
        formatted_parts.append(f"{header}\n{chunk['text']}")

    return notice_prefix + "\n\n---\n\n".join(formatted_parts)


# ─────────────────────────────────────────────────────────────────────────────
# Gemini model (lazy-loaded with search tool)
# ─────────────────────────────────────────────────────────────────────────────
_gemini_model = None


def _get_gemini():
    global _gemini_model
    if _gemini_model is None:
        import google.generativeai as genai
        genai.configure(api_key=config.GEMINI_API_KEY)
        _gemini_model = genai.GenerativeModel(
            model_name=config.GEMINI_MODEL,
            tools=[search_university_documents],
            system_instruction=SYSTEM_PROMPT,
            generation_config={
                "temperature":       0.1,   # factual, reproducible
                "max_output_tokens": 1024,
                "top_p":             0.8,
            },
        )
        logger.info("[LLM] Gemini Agentic Tool Model loaded: %s", config.GEMINI_MODEL)
    return _gemini_model


def verify_gemini_connection() -> bool:
    """Startup verification to confirm Gemini API key and model availability."""
    try:
        model = _get_gemini()
        # Light verification
        res = model.count_tokens("University Student Support System Test")
        logger.info("[LLM] Gemini API verified successfully. Token count test passed: %s tokens", res.total_tokens)
        return True
    except Exception as exc:
        logger.error("[LLM] Failed to verify Gemini model connectivity: %s", exc)
        return False



# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def ask(
    query: str,
    history: list[dict] = None,
    category_hint: Optional[str] = None,
    notices: Optional[list[dict]] = None,
) -> dict:
    """
    Agentic RAG pipeline: Gemini autonomously decides whether and what to search
    in the university documents using native tool calling.

    Args:
        query:         Student's raw question (e.g. 'can i get these things without winning').
        history:       List of past {role, content} dicts (multi-turn memory).
        category_hint: Optional category hint.
        notices:       Live campus notices (active + unexpired). Those matching the
                       student's message are attached to the first search result.

    Returns:
        {
            "answer":        str,
            "confidence":    "high" | "medium" | "low",
            "escalate":      bool,   # True for low AND medium confidence
            "escalate_soft": bool, # True only for medium
            "sources":       list[str],  # extracted from Sources block or metadata
            "chunks_used":   int,
        }
    """
    if history is None:
        history = []

    # Check academic integrity and prompt injection guardrails first
    guardrail_refusal = check_guardrails(query)
    if guardrail_refusal:
        logger.info("[GUARDRAILS] Intercepted policy violation query: '%s'", query[:60])
        return {
            "answer":        guardrail_refusal,
            "confidence":    "high",
            "escalate":      False,
            "escalate_soft": False,
            "sources":       [],
            "chunks_used":   0,
        }

    # Initialize request-scoped tracking state
    tracker = _SearchTracker()
    if notices:
        from rag.notice_matcher import match_notices, format_notices_for_prompt, AI_MIN_SCORE
        # Include the previous user turn so follow-ups ("what's the deadline for that?") still match.
        prev_user = next((m.get("content", "") for m in reversed(history) if m.get("role") == "user"), "")
        matched = match_notices(f"{prev_user} {query}", notices, min_score=AI_MIN_SCORE, limit=2)
        if matched:
            tracker.notice_block = format_notices_for_prompt(matched)
    token = _current_tracker.set(tracker)

    model = _get_gemini()


    # Build Gemini chat history from conversation memory
    gemini_history = []
    for msg in history:
        role = "model" if msg.get("role") in ("assistant", "model") else "user"
        content = msg.get("content", "").strip()
        if content:
            gemini_history.append({
                "role":  role,
                "parts": [{"text": content}],
            })

    try:
        chat = model.start_chat(
            history=gemini_history,
            enable_automatic_function_calling=True,
        )

        response = chat.send_message(query.strip())
        answer_text = response.text.strip()

    except Exception as exc:
        logger.error("[LLM] Error during Gemini chat generation: %s", exc)
        _current_tracker.reset(token)
        return {
            "answer":        ESCALATION_MESSAGE,
            "confidence":    "low",
            "escalate":      True,
            "escalate_soft": False,
            "sources":       [],
            "chunks_used":   0,
        }

    # Determine confidence and escalation
    if tracker.queries_run:
        # Tool was called: use confidence from retrieved chunks
        confidence = tracker.last_confidence
    else:
        # No search tool needed (e.g. greeting or conversational clarification)
        confidence = "high"

    # Extract citations from answer or retrieved chunks
    sources = _extract_sources(answer_text)
    if not sources and tracker.chunks_used:
        # Fallback: extract unique doc names from chunks actually retrieved
        seen_docs = set()
        for c in tracker.chunks_used:
            doc_name = c.get("doc_name")
            if doc_name and doc_name not in seen_docs:
                seen_docs.add(doc_name)
                sources.append(doc_name)

    is_medium = confidence == "medium"
    is_low = confidence == "low" or "couldn't find reliable information" in answer_text.lower()

    if is_low:
        confidence = "low"

    retrieved_snippets = []
    for c in tracker.chunks_used[:3]:
        doc = c.get("doc_name") or "Unknown"
        text = (c.get("text") or "").strip()
        if text:
            snippet = text[:200] + ("..." if len(text) > 200 else "")
            retrieved_snippets.append(f"[{doc}] {snippet}")

    chunks_count = len(tracker.chunks_used)
    _current_tracker.reset(token)

    return {
        "answer":             answer_text,
        "confidence":         confidence,
        "escalate":           is_low or is_medium,
        "escalate_soft":      is_medium,
        "sources":            sources,
        "chunks_used":        chunks_count,
        "retrieved_snippets": retrieved_snippets,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Private helpers
# ─────────────────────────────────────────────────────────────────────────────

def _extract_sources(answer_text: str) -> list[str]:
    """
    Extract citation lines from the **Sources:** block at the end of the answer.
    """
    header_match = re.search(
        r"\*{0,2}sources\*{0,2}\s*:?\s*\n",
        answer_text,
        re.IGNORECASE,
    )
    if not header_match:
        return []

    after_header = answer_text[header_match.end():].strip()
    sources = []
    for line in after_header.splitlines():
        source = re.sub(r"^[\s•\-\*\u2022\u2023\u25e6\d\.\)]+", "", line).strip()
        if not source:
            break
        lower = source.lower()
        if any(marker in lower for marker in (
            "is there anything", "hope this helps", "feel free", "let me know",
            "please note", "for more", "if you have",
        )):
            break
        sources.append(source)

    return sources
