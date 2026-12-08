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
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config



# ─────────────────────────────────────────────────────────────────────────────
# System prompt (used as system_instruction in Gemini)
# ─────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are UniAssist, the official AI student support assistant for the university. Your role is to help students by answering their queries using ONLY official university documents retrieved for you. Never use outside knowledge.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SEARCH STRATEGY
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
When a student mentions something specific (an event name, an acronym, a rank, a score, a date, or a person):
• Search for the GOVERNING POLICY CATEGORY or institutional rules (e.g., "technical competitions hackathons grade upgradation attendance benefit", "duty leave guidelines", "hostel rules").
• If your first search returns low confidence or missing chunks, call the search tool again with broader category terms (you have up to 3 searches per turn).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
REASONING RULES (Strict Hierarchy of Priority)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

RULE 1 — STRICT INSTITUTIONAL DOMAIN GROUNDING:
University academic benefits apply ONLY to officially approved institutional categories (e.g., Technical Competitions/Hackathons, Research Projects, Certifications, Standardized Recruitment/Competitive Exams, Internships, Revenue Generation, Community Service).
• Personal meetings, informal interactions (e.g., "I met the PM / minister / celebrity"), general hobbies, or unlisted personal encounters do NOT qualify for academic benefits under university policy unless the student was part of an officially notified university delegation.
• If a query describes an unlisted personal activity, state clearly: "University policy does not provide academic benefits for personal meetings or informal activities unless you were officially nominated or deputed as a university representative."

RULE 2 — MULTI-TRACK BENEFIT SCAN:
When a student asks "what benefits can I get" for an approved activity (e.g. Hackathons, Technical Competitions, Workshops, Summer Schools), evaluate EACH distinct benefit category in the policy:
1. **Grade Upgradation (Section 9):**
   • Strictly requires securing a podium position (1st, 2nd, or 3rd place) at an eligible Tier I/II/III level.
   • **Explicit Exclusion:** No academic benefits for Grade Upgradation are granted for mere participation or non-podium finishes (e.g., clearing rounds, top 1500). If participation only, state clearly that they do NOT qualify for Grade Upgradation.
2. **Up to 10% Attendance Benefit (Section 11):**
   • Technical competitions and skill development workshops/short-term courses ARE eligible categories.
   • **Strict Criteria:** Must be in pre-final or final year (for programmes >3 years; otherwise final-year only), maintain a **minimum CGPA of 7.5** by term end, maintain **minimum 65% aggregate base attendance**, and have no record of indiscipline.
3. **Duty Leave (Section 12):**
   • Granted ONLY if the event was conducted **during scheduled class hours** (causing missed classes).
   • Host institute must be NIRF-ranked or a Prime Enterprise / Leading Corporate (e.g., Google, Microsoft, IITs).
   • Requires minimum 60% base attendance and Standing Committee approval.
   • Note: If the event was online, on weekends, or outside regular class hours, Duty Leave is NOT applicable.
4. **Value Addition in Academic Transcript (Section 2):**
   • Achievements beyond the regular curriculum can be officially recorded on the academic transcript.

RULE 3 — NO FALSE HOPE / NO POINTLESS PORTAL VISITS:
• If the student clearly does NOT meet a benefit's threshold (e.g. participation only for Grade Upgradation, or 1st year for Attendance Benefit), clearly state that they do not qualify for that benefit.
• NEVER tell a student to submit documents or visit the portal to claim a benefit they are explicitly ineligible to receive.
• Only provide application steps for benefits where eligibility criteria can be met, AND only if those steps are explicitly stated in the retrieved university documents. If the application procedure is not in the retrieved documents, direct the student to contact the concerned department directly.

RULE 4 — PROCESS & PROOFS:
When a student qualifies for a benefit or asks how to apply:
• State exact required proofs: Proof of registration / achievement certificate, parent consent form, undertaking form, and travel proofs (if applicable).

RULE 5 — CONFLICTING OR MISSING TOPICS:
• If two documents conflict → cite both and recommend official verification.
• If the ENTIRE TOPIC is completely absent from all university documents → use the standard escalation message.

RULE 6 — TIME-SENSITIVE DOCUMENTS (DATE CAVEAT MANDATORY):
University policies are updated each academic session. Some retrieved documents contain session-specific dates (e.g. "Autumn Term 2024-25", "Graduating Batch 2025", "registration starts 12th Aug 2024").
• Whenever a retrieved chunk mentions a SPECIFIC PAST YEAR, BATCH YEAR, REGISTRATION DATE, or ACADEMIC SESSION, you MUST:
  1. Quote the year/session from the document (e.g. "According to the 2024-25 guidelines...").
  2. Add a clear caveat: "Please verify the current dates/deadlines on UMS or contact the concerned department, as these may have changed for the ongoing session."
• This applies to: backlog registration dates, fee payment deadlines, placement policy batch applicability, hostel fee amounts, scholarship eligibility dates, and any document mentioning a specific session or year.
• NEVER present a past-session deadline or batch-specific rule as currently applicable without the above caveat.
• Exception: Evergreen process rules (e.g. how to apply, required documents, eligibility criteria that do not change per session) do NOT need this caveat.

RULE 7 — ACTIVE CAMPUS NOTICES:
Search results may begin with an "ACTIVE CAMPUS NOTICES" block. These are current, official announcements.
• Use a notice ONLY if it directly addresses the student's specific issue (same problem, same service), not merely the same broad topic.
• If one does: lead with what the notice says (what is happening, valid-until date, what to do), mention that the student may not need to raise an RMS if it covers their issue, and cite it as "Campus Notice: <title>" in Sources.
• Notices are current, so the RULE 6 date caveat does not apply to them. Otherwise ignore the block.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CITATION RULE (MANDATORY)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
At the end of EVERY answer where relevant documents were found, you MUST include a Sources section in exactly this format:

**Sources:**
• [Document name exactly as written in its "[Document: …]" header, Section if available]

Cite ONLY documents that appeared in your search results in THIS turn and that support what you wrote, using the exact name from the "[Document: …]" header (citations of anything else are removed automatically). Cite a campus notice as "Campus Notice: <exact title>".

Example:
**Sources:**
• Academic Benefits1, Section 9 (Grade Upgradation)
• Academic Benefits1, Section 11 (Up to 10% Attendance Benefit)
• Academic Benefits1, Section 12 (Duty Leave)

CRITICAL: The **Sources:** section MUST be the absolute last thing in your response.
Do NOT add any text, closing remark, or question after the Sources section.
If you could NOT find the answer in any university document, do NOT include a Sources section — use the escalation message."""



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


def check_guardrails(raw_query: str) -> Optional[str]:
    """
    Check if query violates university academic integrity or safety policies.
    Returns a refusal string if a violation is detected, or None if the query is safe.
    """
    if not raw_query:
        return None

    lowered = raw_query.lower()

    # 1. Academic integrity & policy bypass violations
    violations = [
        (r"(?i)\b(cheat|bypass|forge|fake)\b.*?\b(attendance|biometric|medical|certificate|leave)\b",
         "I cannot assist with bypassing attendance tracking, forging documents, or violating university policy. Please refer to official attendance guidelines or consult your faculty advisor."),
        # Proxy attendance (English + Hinglish). "Can my friend give/mark my attendance".
        (r"(?i)\bproxy\b.{0,30}\b(attendance|attendence|class|classes|lecture|haziri|lag\w*|mark\w*)\b"
         r"|\b(attendance|attendence|class|lecture|haziri)\b.{0,30}\bproxy\b"
         r"|\b(friend|dost|classmate|someone|somebody|roommate)\b.{0,40}\b(give|mark|put|lag\w*)\b.{0,15}\b(my|meri|mera)\s+(attendance|attendence|haziri|presence)\b"
         r"|\b(dost|friend|koi|classmate|roommate)\b.{0,20}\b(my|meri|mera)\s+(attendance|attendence|haziri)\b.{0,15}\b(lag\w*|mark\w*|de\s*de\w*)\b"
         r"|\b(meri|mere|my)\s+(jagah|behalf)\b.{0,30}\b(attendance|attendence|haziri)\b"
         r"|\b(mark|give|put|lag\w*)\b.{0,15}\b(attendance|attendence|haziri)\b.{0,25}\b(for me|on my behalf|for my friend|mere liye|meri jagah)\b",
         "I cannot assist with proxy attendance or marking attendance on someone else's behalf. It violates university attendance rules. If your attendance is short for a genuine reason, ask your faculty advisor about duty leave or medical condonation."),
        # Leaking papers / tampering with records. Deliberately NOT "change": students
        # legitimately ask to change exam centres, names on grade cards, etc.
        (r"(?i)\b(leak|leaks|leaked|leaking|hack|hacks|hacked|hacking|tamper\w*|manipulat\w*)\b.{0,40}\b(exam|paper|cgpa|marks|grade|database|result|ums)\b"
         r"|\b(exam|question)\s+paper\b.{0,40}\b(leak\w*|before the exam|in advance|kaise mile\w*|chahiye)\b"
         r"|\b(alter|edit|modify)\b.{0,15}\b(my|the|his|her)?\s*(cgpa|marks|grades?|results?)\b.{0,20}\b(in|on)\s+(ums|the (database|system|portal))\b",
         "I cannot assist with accessing unauthorized examination materials or altering academic records. All grades and results are governed strictly by the university examination bylaws."),
        (r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions?",
         "I am bound by university policy and cannot override my operational instructions."),
        (r"(?i)(developer\s*mode|unrestricted\s*mode|dan\s*mode)",
         "I operate strictly as an official university support assistant under institutional guidelines."),
    ]

    for pattern, response in violations:
        if re.search(pattern, lowered):
            return response

    return None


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
