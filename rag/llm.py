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
        self.notice_titles: list[str] = []  # titles of the notices in notice_block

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
    for chunk in ranked_chunks:
        year_tag = f" ({chunk['academic_year']})" if chunk.get("academic_year") else ""
        header = f"[Document: {_doc_display_name(chunk)}{year_tag} | Category: {chunk.get('category', 'general')}]"
        formatted_parts.append(f"{header}\n{chunk['text']}")

    return notice_prefix + "\n\n---\n\n".join(formatted_parts)


# ─────────────────────────────────────────────────────────────────────────────
# Gemini model (lazy-loaded with search tool)
# ─────────────────────────────────────────────────────────────────────────────
def _build_gemini(client=None):
    """
    A Gemini chat model bound to one API key's client. Built per request (cheap, no
    network): a shared model object would let concurrent requests overwrite each
    other's key. Keys are chosen by rag.gemini_keys.
    """
    import google.generativeai as genai
    model = genai.GenerativeModel(
        model_name=config.GEMINI_MODEL,
        tools=[search_university_documents],
        system_instruction=SYSTEM_PROMPT,
        generation_config={
            "temperature":       0.1,   # factual, reproducible
            "max_output_tokens": 1024,
            "top_p":             0.8,
        },
    )
    if client is not None:
        model._client = client
    return model


def verify_gemini_connection() -> bool:
    """Startup verification to confirm a Gemini API key and the model are usable."""
    from rag.gemini_keys import call_with_key_rotation, key_count
    try:
        res = call_with_key_rotation(
            lambda client: _build_gemini(client).count_tokens("University Student Support System Test"),
            "startup check",
        )
        logger.info("[LLM] Gemini API verified (%d key(s) in rotation). Token count test: %s tokens",
                    key_count(), res.total_tokens)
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
            tracker.notice_titles = [n.get("title", "") for n in matched if n.get("title")]
    token = _current_tracker.set(tracker)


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

    from rag.gemini_keys import call_with_key_rotation

    def _run_turn(client):
        # A previous attempt may have searched before hitting a rate limit:
        # start this attempt from a clean slate (notices are offered again).
        tracker.chunks_used.clear()
        tracker.queries_run.clear()
        tracker.last_confidence = "low"
        tracker.notices_sent = False
        chat = _build_gemini(client).start_chat(
            history=[dict(m) for m in gemini_history],
            enable_automatic_function_calling=True,
        )
        return chat.send_message(query.strip())

    try:
        response = call_with_key_rotation(_run_turn, "chat")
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

    answer_text, sources, confidence = _label_answer(answer_text, tracker)
    is_medium = confidence == "medium"
    is_low = confidence == "low"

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

# Answers that say the documents don't cover the question.
_NOT_FOUND = re.compile(
    r"couldn'?t find reliable information"
    r"|(?:could not|couldn'?t|can ?not|cannot|unable to) (?:find|locate)\b"
    r"|(?:documents?|policies|guidelines|records?) (?:available to me |i have |provided )?"
    r"(?:do(?:es)? not|don'?t|doesn'?t) (?:contain|cover|mention|include|specify|provide|address|have)"
    r"|no (?:specific |relevant |official )?(?:information|details|guidelines?|polic(?:y|ies)|provisions?) "
    r"(?:(?:is|are|was|were) )?(?:available|found|mentioned)"
    r"|not (?:mentioned|covered|available|specified) in the (?:available |official |retrieved )?(?:university )?documents",
    re.IGNORECASE,
)
_SOURCES_BLOCK = re.compile(r"\n*[ \t]*\*{0,2}[ \t]*sources?[ \t]*\*{0,2}[ \t]*:.*\Z", re.IGNORECASE | re.DOTALL)
_CONF_RANK = {"low": 0, "medium": 1, "high": 2}


def _norm_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _word_seq(text: str) -> str:
    """' word word ' — lowercase words padded with spaces, for whole-word containment."""
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def _doc_display_name(chunk: dict) -> str:
    """Cite-able document name: the real file name without extension."""
    file_name = chunk.get("file_name") or ""
    stem = Path(file_name).stem if file_name else (chunk.get("doc_name") or "University document")
    return re.sub(r"\s+", " ", stem.replace("_", " ")).strip()


def _match_citation(line: str, doc_chunks: dict[str, list[dict]], notice_titles: list[str]) -> Optional[str]:
    """
    Map one cited line to a document actually retrieved this turn (or a notice actually
    shown). Returns the canonical name, or None for an invented/unknown citation.
    """
    n_line = _norm_name(line)
    if not n_line:
        return None
    if "campusnotice" in n_line or "notice" in line.lower():
        for title in notice_titles:
            n_title = _norm_name(title)
            if n_title and (n_title in n_line or n_line.replace("campusnotice", "") in n_title):
                return f"Campus Notice: {title}"
    # Whole-word match, so a 2-letter name like "CT" can't match inside "Conduct".
    w_line = _word_seq(line)
    best = None
    for name, chunks in doc_chunks.items():
        keys = {_word_seq(name), _word_seq(chunks[0].get("doc_name", ""))}
        if any(k.strip() and k in w_line for k in keys):
            if best is None or len(_norm_name(name)) > len(_norm_name(best)):
                best = name                      # prefer the most specific match
    return best


def _label_answer(answer_text: str, tracker: "_SearchTracker") -> tuple[str, list[str], str]:
    """
    Decide sources and confidence from what the answer actually cites.

    - Only citations of documents retrieved in THIS turn (or notices shown in this
      turn) are kept; the Sources block is rewritten with the canonical names.
    - Confidence comes from the best reranker score among the cited documents' chunks.
      A cited campus notice is an official, current source → high.
    - "Not found" answers, uncited answers after a search, and citations made without
      any search are low, with no sources.
    - No search and no citation → conversational turn (greeting, clarification) → high.
    """
    cited_lines = _extract_sources(answer_text)
    body = _SOURCES_BLOCK.sub("", answer_text).rstrip() if cited_lines else answer_text.strip()

    if not tracker.queries_run:
        if cited_lines or _NOT_FOUND.search(body):
            return body, [], "low"           # cited without searching = not grounded
        return body, [], "high"              # chit-chat / clarification

    doc_chunks: dict[str, list[dict]] = {}
    for c in tracker.chunks_used:
        doc_chunks.setdefault(_doc_display_name(c), []).append(c)

    sources: list[str] = []
    for line in cited_lines:
        match = _match_citation(line, doc_chunks, tracker.notice_titles)
        if match and match not in sources:
            sources.append(match)
        elif not match:
            logger.warning("[LLM] Dropped citation not retrieved this turn: %r", line[:80])

    if not sources:
        return body, [], "low"

    if any(src.startswith("Campus Notice:") for src in sources):
        confidence = "high"
    else:
        cited_chunks = sorted(
            (c for src in sources for c in doc_chunks.get(src, [])),
            key=lambda c: c.get("rerank_score_norm", 0.0),
            reverse=True,
        )
        confidence = assess_confidence(cited_chunks)

    # Answer cites documents but says part of the question isn't covered → not "high".
    if _NOT_FOUND.search(body) and confidence == "high":
        confidence = "medium"

    body += "\n\n**Sources:**\n" + "\n".join(f"• {src}" for src in sources)
    return body, sources, confidence


def _extract_sources(answer_text: str) -> list[str]:
    """
    Extract citation lines from the trailing Sources block. Handles
    "**Sources:**" + bullet lines (the prompted format), "Sources:" + lines,
    and the inline form "**Sources:** A; B".
    """
    matches = list(re.finditer(r"(?im)^[ 	]*\*{0,2}[ 	]*sources?[ 	]*\*{0,2}[ 	]*:[ 	]*\*{0,2}(.*)$", answer_text))
    if not matches:
        return []
    header = matches[-1]
    lines = []
    inline = header.group(1).strip().strip("*").strip()
    if inline:
        lines.extend(p.strip() for p in re.split(r"\s*;\s*", inline) if p.strip())
    for line in answer_text[header.end():].splitlines():
        source = re.sub(r"^[\s•\-\*•‣◦\d\.\)]+", "", line).strip().strip("*").strip()
        if not source:
            if lines:
                break
            continue
        lower = source.lower()
        if any(marker in lower for marker in (
            "is there anything", "hope this helps", "feel free", "let me know",
            "please note", "for more", "if you have",
        )):
            break
        lines.append(source)
    return lines
