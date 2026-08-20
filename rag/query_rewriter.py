"""
rag/query_rewriter.py

LLM-based query rewriting and contextual coreference resolution.
Transforms noisy, abbreviated, or conversational follow-up student queries
into clean, standalone, search-engine-optimized keyword queries for BM25 + Vector DB.
"""

import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

_rewriter_model = None

_SYSTEM_INSTRUCTION = """You are an academic query optimizer for a university documentation search engine.
Your task is to convert raw student questions into clear, standalone, search-optimized English queries.

Rules:
1. Contextual Resolution: If prior conversation turns are provided, resolve all pronouns and conversational references (e.g., 'these things', 'this rule', 'without winning', 'how to apply', 'can I do that', 'is it allowed') into a fully self-contained question about the specific topic discussed.
2. Acronym Expansion: Expand all university acronyms, abbreviations, and informal shorthand:
   - "sih" -> "Smart India Hackathon"
   - "gfg" -> "GeeksforGeeks competition"
   - "cgpa" / "gpa" -> "cumulative grade point average"
   - "sgpa" -> "semester grade point average"
   - "atkt" / "arrear" / "reappear" -> "backlog failed subject reappear"
   - "nptel" -> "NPTEL online course certification"
   - "mooc" -> "Massive Open Online Course"
   - "rpl" -> "Recognition of Prior Learning"
   - "edu" / "edu revolution" -> "EDU Revolution academic framework"
   - "dsr" -> "Division of Student Relationship"
   - "daa" -> "Division of Academic Affairs"
   - "tpo" -> "Training and Placement Office"
3. Output ONLY the clean, standalone search query string. Do NOT add quotes, markdown, prefixes, or explanations."""


def _get_rewriter():
    global _rewriter_model
    if _rewriter_model is None:
        try:
            import google.generativeai as genai
            genai.configure(api_key=config.GEMINI_API_KEY)
            _rewriter_model = genai.GenerativeModel(
                model_name=config.GEMINI_MODEL,
                system_instruction=_SYSTEM_INSTRUCTION,
                generation_config={
                    "temperature": 0.1,
                    "max_output_tokens": 500,
                },
            )
        except Exception as exc:
            print(f"[REWRITER] Could not load rewriter model: {exc}")
            _rewriter_model = "FAILED"
    return _rewriter_model


def rewrite_query(query: str, history: Optional[list[dict]] = None) -> str:
    """
    Rewrite a student query into clean, standalone retrieval-ready English using Gemini.
    Resolves conversational pronouns and context if history is provided.
    """
    query = query.strip()
    if not query or len(query) < 3:
        return query

    model = _get_rewriter()
    if model == "FAILED":
        return query

    try:
        # Build prompt with conversation context if available
        context_parts = []
        if history:
            # Use up to the last 2 conversation turns (4 messages) for context
            recent_turns = history[-4:]
            for turn in recent_turns:
                role = "Student" if turn.get("role") in ("user",) else "University AI"
                content = turn.get("content", "").strip()
                # Clean any sources blocks from assistant content for cleaner rewriter context
                content = re.sub(r"\*{0,2}sources\*{0,2}\s*:[\s\S]*", "", content, flags=re.IGNORECASE).strip()
                if content:
                    context_parts.append(f"{role}: {content}")

        if context_parts:
            context_str = "\n".join(context_parts)
            prompt = (
                f"Conversation history:\n{context_str}\n\n"
                f"Current student question: {query}\n\n"
                f"Standalone Search Query:"
            )
        else:
            prompt = f"Student question: {query}\n\nStandalone Search Query:"

        response = model.generate_content(prompt)
        rewritten = response.text.strip()

        # Clean any quotes or leading labels
        rewritten = re.sub(
            r"^(Standalone Search Query|Search Query|Rewritten Query|Query|Rewrite):\s*",
            "",
            rewritten,
            flags=re.IGNORECASE,
        )
        rewritten = rewritten.strip("\"'`")
        rewritten = " ".join(rewritten.split())

        # Fallback if model returned something empty or too short
        if not rewritten or len(rewritten.split()) < 2:
            return query

        return rewritten

    except Exception as exc:
        print(f"[REWRITER] Rewrite failed: {exc}")
        return query
