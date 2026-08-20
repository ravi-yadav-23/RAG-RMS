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

import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from rag.retriever import retrieve
from rag.reranker import rerank, assess_confidence
from rag.context_builder import SYSTEM_PROMPT, ESCALATION_MESSAGE

# ─────────────────────────────────────────────────────────────────────────────
# Request-scoped state for tracking tool execution per ask() call
# ─────────────────────────────────────────────────────────────────────────────
class _SearchTracker:
    def __init__(self):
        self.chunks_used: list[dict] = []
        self.last_confidence: str = "high"
        self.queries_run: list[str] = []

    def reset(self):
        self.chunks_used.clear()
        self.last_confidence = "high"
        self.queries_run.clear()


_tracker = _SearchTracker()


def search_university_documents(query: str) -> str:
    """
    Search official university regulations, policies, academic guidelines, attendance rules,
    examination bylaws, and student welfare documentation for verified information.

    Args:
        query: The search term or policy question to look up in university documentation.

    Returns:
        Formatted excerpts and policy guidelines from official university documents.
    """
    query_clean = query.strip()
    if not query_clean:
        return "No search query provided."

    if len(_tracker.queries_run) >= 2:
        return "Maximum search limit reached for this question. Synthesize the final answer using the excerpts already retrieved above."

    _tracker.queries_run.append(query_clean)
    print(f"[TOOL] Searching university documents for: '{query_clean}'")

    # Step 1: Hybrid BM25 + Semantic Retrieval
    raw_chunks = retrieve(
        query_clean,
        top_k=config.TOP_K_RETRIEVAL,
    )

    if not raw_chunks:
        _tracker.last_confidence = "low"
        return "No relevant university documents found for this specific search query."

    # Step 2: Cross-Encoder Reranking
    ranked_chunks = rerank(query_clean, raw_chunks, top_k=config.TOP_K_RERANK)
    _tracker.chunks_used.extend(ranked_chunks)

    # Step 3: Assess Confidence
    confidence = assess_confidence(ranked_chunks)
    _tracker.last_confidence = confidence

    # Step 4: Format chunks for Gemini
    formatted_parts = []
    for i, chunk in enumerate(ranked_chunks, 1):
        year_tag = f" ({chunk['academic_year']})" if chunk.get("academic_year") else ""
        header = f"[Document {i}: {chunk['doc_name']}{year_tag} | Category: {chunk.get('category', 'general')}]"
        formatted_parts.append(f"{header}\n{chunk['text']}")

    return "\n\n---\n\n".join(formatted_parts)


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
        print(f"[LLM] Gemini Agentic Tool Model loaded: {config.GEMINI_MODEL}")
    return _gemini_model


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def ask(
    query: str,
    history: list[dict] = None,
    category_hint: Optional[str] = None,
) -> dict:
    """
    Agentic RAG pipeline: Gemini autonomously decides whether and what to search
    in the university documents using native tool calling.

    Args:
        query:         Student's raw question (e.g. 'can i get these things without winning').
        history:       List of past {role, content} dicts (multi-turn memory).
        category_hint: Optional category hint.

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

    # Reset per-request tracking state
    _tracker.reset()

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
        print(f"[LLM] Error during Gemini chat generation: {exc}")
        return {
            "answer":        ESCALATION_MESSAGE,
            "confidence":    "low",
            "escalate":      True,
            "escalate_soft": False,
            "sources":       [],
            "chunks_used":   0,
        }

    # Determine confidence and escalation
    if _tracker.queries_run:
        # Tool was called: use confidence from retrieved chunks
        confidence = _tracker.last_confidence
    else:
        # No search tool needed (e.g. greeting or conversational clarification)
        confidence = "high"

    # Extract citations from answer or retrieved chunks
    sources = _extract_sources(answer_text)
    if not sources and _tracker.chunks_used:
        # Fallback: extract unique doc names from chunks actually retrieved
        seen_docs = set()
        for c in _tracker.chunks_used:
            doc_name = c.get("doc_name")
            if doc_name and doc_name not in seen_docs:
                seen_docs.add(doc_name)
                sources.append(doc_name)

    is_medium = confidence == "medium"
    is_low = confidence == "low" or "couldn't find reliable information" in answer_text.lower()

    if is_low:
        confidence = "low"

    return {
        "answer":        answer_text,
        "confidence":    confidence,
        "escalate":      is_low or is_medium,
        "escalate_soft": is_medium,
        "sources":       sources,
        "chunks_used":   len(_tracker.chunks_used),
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
