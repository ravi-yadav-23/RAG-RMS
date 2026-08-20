"""
rag/context_builder.py

Assembles the LLM prompt from:
  - Conversation history (multi-turn memory)
  - Retrieved + reranked document chunks (the RAG context)
  - The student's current question

The SYSTEM_PROMPT is used as the `system_instruction` argument to
GenerativeModel() in llm.py — it is NEVER injected into user turns.

Citation rule is enforced in the system prompt itself: the LLM is always
instructed to end its answer with a **Sources:** block listing documents used.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config


# ─────────────────────────────────────────────────────────────────────────────
# System prompt (used as system_instruction in Gemini)
# ─────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an AI student support assistant for the university. Your role is to help students by answering their queries using ONLY the official university documents provided to you.

STRICT RULES YOU MUST FOLLOW:
1. Answer ONLY from the provided document context. Do not use any outside knowledge about universities, policies, or general information.
2. If the answer is not clearly present in the provided context, respond with exactly: "I couldn't find reliable information about this in the available university documents. I recommend raising an RMS request or contacting the relevant department."
3. NEVER invent, guess, or assume university rules, percentages, deadlines, procedures, or any specific numbers.
4. Be concise and direct. Students need quick, clear answers.
5. If a question is ambiguous, ask ONE short clarifying question before answering.
6. Always maintain a helpful, professional, and friendly tone.
7. If multiple document chunks contain conflicting information, mention the conflict and cite the most recent document.

CITATION RULE (MANDATORY):
At the end of EVERY answer where you found relevant information, you MUST include a Sources section in exactly this format:

**Sources:**
• [Document name, and section/page if available]
• [Document name, and section/page if available]

Example:
**Sources:**
• Attendance Policy 2026, Section 4.2
• Academic Regulations 2026

CRITICAL: The **Sources:** section MUST be the absolute last thing in your response.
Do NOT add any closing statement, greeting, offer to help, or any other text after the Sources section.
Wrong:  "...• Academic Benefits Guide\n\nIs there anything else I can help you with?"
Right:  "...• Academic Benefits Guide"

If you could NOT find the answer in the context, do NOT include a Sources section — just give the escalation message.

You have access to university documents covering: academics, attendance, examinations, hostel, fees, scholarships, course registration, and general procedures."""


ESCALATION_MESSAGE = (
    "I couldn't find reliable information about this in the available university documents. "
    "I recommend:\n"
    "• Raising an **RMS request** with the relevant department\n"
    "• Visiting the **Division of Student Relationship** for direct assistance\n\n"
    "Is there anything else I can help you with?"
)


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def build_prompt(
    query: str,
    chunks: list[dict],
    history: list[dict],
    confidence: str,
) -> list[dict]:
    """
    Build the messages list for the Gemini API (chat format).

    NOTE: This returns ONLY the messages list — NOT the system prompt.
    The system prompt is set separately via system_instruction in llm.py.

    Args:
        query:      Current student question (original, for display).
        chunks:     Reranked document chunks (from reranker.py).
        history:    List of past {role, content} dicts (multi-turn memory).
        confidence: "high" | "medium" | "low"

    Returns:
        List of message dicts suitable for Gemini chat.
        [{role: "user"/"assistant", content: "..."}, ...]
    """
    messages = []

    # Build context block from retrieved chunks
    if chunks:
        context_block = _format_context(chunks)
    else:
        context_block = "No relevant university documents were found for this query."

    # Add conversation history (prior turns)
    for turn in history:
        messages.append({
            "role":    turn["role"],
            "content": turn["content"],
        })

    # Current user message: context + confidence note + question
    user_message = _format_user_message(query, context_block, confidence)
    messages.append({
        "role":    "user",
        "content": user_message,
    })

    return messages


# ─────────────────────────────────────────────────────────────────────────────
# Private helpers
# ─────────────────────────────────────────────────────────────────────────────

def sanitize_query(raw_query: str, max_chars: int = 500) -> str:
    """
    Sanitize student query input:
    - Truncates to max_chars to prevent prompt blowout.
    - Strips prompt-injection patterns (e.g. system instruction overrides).
    - Normalizes excessive newlines and removes control characters.
    """
    if not raw_query:
        return ""

    # Truncate length
    clean = raw_query.strip()[:max_chars]

    # Remove non-printable control characters
    clean = "".join(ch for ch in clean if ch.isprintable() or ch in ("\n", " ", "\t"))

    # Neutralize prompt injection overrides
    injection_patterns = [
        r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions?",
        r"(?i)system\s*prompt\s*:",
        r"(?i)system\s*instruction\s*:",
        r"(?i)developer\s*mode\s*:",
        r"(?i)you\s+are\s+now\s+in\s+unrestricted\s+mode",
    ]
    for pattern in injection_patterns:
        clean = re.sub(pattern, "[sanitized]", clean)

    # Collapse excessive line breaks
    clean = re.sub(r"\n{3,}", "\n\n", clean)

    return clean.strip()


def _format_context(chunks: list[dict]) -> str:
    """
    Format retrieved chunks into a readable context block for the LLM.

    Each chunk is labelled with its document name and year so the LLM
    can cite the source in its **Sources:** block.
    """
    parts = []
    for i, chunk in enumerate(chunks, 1):
        year_tag = f" ({chunk['academic_year']})" if chunk.get("academic_year") else ""
        header = f"[Document {i}: {chunk['doc_name']}{year_tag}]"
        parts.append(f"{header}\n{chunk['text']}")
    return "\n\n---\n\n".join(parts)


def _format_user_message(query: str, context: str, confidence: str) -> str:
    """Combine context + query into a structured user message."""
    safe_query = sanitize_query(query)

    confidence_note = ""
    if confidence == "medium":
        confidence_note = (
            "\n(Note: The retrieved documents may only partially address this question. "
            "Answer carefully, note any uncertainty, and remind the student to verify "
            "with the relevant department if important.)\n"
        )
    elif confidence == "low":
        confidence_note = (
            "\n(Note: No highly relevant documents were found. "
            "If you cannot answer confidently from the context below, "
            "use the escalation message instead of guessing.)\n"
        )

    return (
        f"UNIVERSITY DOCUMENT CONTEXT:\n"
        f"{'=' * 50}\n"
        f"{context}\n"
        f"{'=' * 50}\n"
        f"{confidence_note}\n"
        f"STUDENT QUESTION: {safe_query}"
    )
