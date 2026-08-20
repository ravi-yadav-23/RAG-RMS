"""
rag/query_processor.py

Cleans and normalizes student queries before they enter the retrieval pipeline.

Handles:
  - Extra whitespace and trailing punctuation
  - Common Hinglish patterns → English equivalents
  - University-domain spelling corrections
  - Very short queries (< 4 words): context-expanded using conversation history

This runs BEFORE embedding, so both the semantic and BM25 legs benefit.
The original query is preserved for display; only the processed version
is used for retrieval and reranking.
"""

import re
from typing import Optional


# ─────────────────────────────────────────────────────────────────────────────
# Normalization tables
# ─────────────────────────────────────────────────────────────────────────────

# Hinglish → English word/phrase replacements (case-insensitive)
# Order matters: longer phrases first to avoid partial replacements.
_HINGLISH_PATTERNS: list[tuple[str, str]] = [
    # Filler words (remove)
    (r"\bsir\b",                      ""),
    (r"\bmadam\b",                    ""),
    (r"\bji\b",                       ""),
    (r"\bplease\b",                   ""),
    (r"\bpls\b",                      ""),
    # Common Hinglish verbs / phrases
    (r"\bkarna chahiye\b",            "should do"),
    (r"\bkya karna chahiye\b",        "what should i do"),
    (r"\bkaise kare\b",               "how to do"),
    (r"\bkaise karen\b",              "how to do"),
    (r"\bkya hoga\b",                 "what will happen"),
    (r"\bkya hai\b",                  "what is"),
    (r"\bkya hoti hai\b",             "what is"),
    (r"\bkya hota hai\b",             "what is"),
    (r"\bkab tak\b",                  "until when"),
    (r"\bkab se\b",                   "from when"),
    (r"\bkaise\b",                    "how"),
    (r"\bkab\b",                      "when"),
    (r"\bkahan\b",                    "where"),
    (r"\bkyun\b",                     "why"),
    (r"\bkrna\b",                     "to do"),
    (r"\bkarna\b",                    "to do"),
    (r"\bkarni\b",                    "to do"),
    (r"\bkya\b",                      "what"),
    # Common adjectives / nouns
    (r"\bshort hai\b",                "is shortage"),
    (r"\bshort h\b",                  "is shortage"),
    (r"\bshort\b",                    "shortage"),          # "attendance short" → "attendance shortage"
    (r"\bscene\b",                    "situation"),         # "kya scene hai" → "what situation is"
    (r"\bnahi\b",                     "not"),
    (r"\bnhi\b",                      "not"),
    (r"\bnhi mili\b",                 "not received"),
    (r"\bnahi mili\b",                "not received"),
    (r"\bjaldi\b",                    "quickly"),
    (r"\bkuch\b",                     "any"),
    # Possessives
    (r"\bmeri\b",                     "my"),
    (r"\bmera\b",                     "my"),
    (r"\bhmara\b",                    "our"),
    # Prepositions / conjunctions
    (r"\bka\b",                       "of"),
    (r"\bki\b",                       "of"),
    (r"\bke\b",                       "of"),
    (r"\bse\b",                       "from"),
    (r"\bme\b",                       "in"),
    (r"\bmein\b",                     "in"),
    (r"\bpe\b",                       "on"),
    (r"\bpar\b",                      "on"),
    # Verbs
    (r"\bhai\b",                      "is"),
    (r"\bhain\b",                     "are"),
    (r"\bhoti\b",                     "is"),
    (r"\bhoga\b",                     "will be"),
    (r"\bhogi\b",                     "will be"),
    (r"\bmilegi\b",                   "will receive"),
    (r"\bmilega\b",                   "will receive"),
    (r"\bbharna\b",                   "fill"),
    (r"\bjama\b",                     "submit"),
    (r"\bpata\b",                     "know"),
    (r"\bbatao\b",                    "tell"),
]

# University-domain spelling corrections (exact word match, case-insensitive)
_SPELL_MAP: dict[str, str] = {
    "attendence":   "attendance",
    "attendanse":   "attendance",
    "attendenc":    "attendance",
    "attandance":   "attendance",
    "examinaton":   "examination",
    "exmination":   "examination",
    "examintion":   "examination",
    "examiation":   "examination",
    "semister":     "semester",
    "semster":      "semester",
    "scholarshup":  "scholarship",
    "scholorship":  "scholarship",
    "schollarship": "scholarship",
    "hostle":       "hostel",
    "hostl":        "hostel",
    "reapper":      "reappear",
    "reaper":       "reappear",
    "feees":        "fees",
    "fess":         "fees",
    "registeration":"registration",
    "ugraduation":  "graduation",
    "gradution":    "graduation",
    "councelling":  "counselling",
    "counceling":   "counselling",
    "libary":       "library",
    "librabry":     "library",
    "reciet":       "receipt",
    "reciept":      "receipt",
    "certficate":   "certificate",
    "certifcate":   "certificate",
}


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def preprocess_query(
    query: str,
    history: Optional[list[dict]] = None,
) -> str:
    """
    Normalize a student query for retrieval.

    Steps:
      1. Strip & collapse whitespace
      2. Apply Hinglish → English pattern replacements
      3. Correct common university spelling mistakes
      4. If query is very short (< 4 words), attempt context expansion
         using the most recent turn in conversation history

    Note: Abbreviation expansion (sih → Smart India Hackathon, etc.) is handled
    by the LLM query rewriter in rag/query_rewriter.py, called from rag/llm.py
    as Step 1a. This keeps query_processor.py fast and offline.

    The function is conservative: if normalization produces a string that
    is shorter than 3 characters, the original query is returned as-is.

    Args:
        query:    Raw student input.
        history:  List of past {role, content} dicts for context expansion.

    Returns:
        Cleaned, normalized query string.
    """
    text = query.strip()
    if not text:
        return query

    # ── Step 1: Collapse whitespace ────────────────────────────────────────
    text = re.sub(r"\s+", " ", text)

    # ── Step 2: Hinglish normalization ─────────────────────────────────────
    lowered = text.lower()
    for pattern, replacement in _HINGLISH_PATTERNS:
        lowered = re.sub(pattern, replacement, lowered, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", lowered).strip()

    # ── Step 3: Spell correction (word by word) ────────────────────────────
    words = text.split()
    corrected = [_SPELL_MAP.get(w.lower(), w) for w in words]
    text = " ".join(corrected).strip()
    text = re.sub(r"\s+", " ", text).strip()

    # ── Step 4: Short query expansion ─────────────────────────────────────
    if len(text.split()) < 4 and history:
        text = _expand_short_query(text, history)

    # Safety: if we've mangled the query too much, fall back
    if len(text.strip()) < 3:
        return query.strip()

    return text


def get_retrieval_query(query: str, history: Optional[list[dict]] = None) -> str:
    """
    Alias for preprocess_query — semantic name for use in rag/llm.py.
    Returns the processed query used for retrieval (NOT the display query).
    """
    return preprocess_query(query, history)


# ─────────────────────────────────────────────────────────────────────────────
# Private helpers
# ─────────────────────────────────────────────────────────────────────────────

def _expand_short_query(query: str, history: list[dict]) -> str:
    """
    Expand a short/ambiguous query using the most recent assistant turn.

    For example:
        History: "What are the hostel rules?"
        Query: "and fees?"
        Expanded: "hostel fees"

    Strategy: Extract key nouns from the last assistant reply and prepend
    them to the current query if they're not already present.
    """
    # Find the most recent user turn's topic from the last assistant message
    last_assistant = None
    for turn in reversed(history):
        if turn.get("role") == "assistant" or turn.get("role") == "model":
            last_assistant = turn.get("content", "")
            break

    if not last_assistant:
        return query

    # Extract the first 6 meaningful words from the last assistant response
    # as context nouns (ignore stop words)
    _STOP = {"the", "a", "an", "is", "are", "was", "i", "you", "it", "of",
             "to", "in", "and", "or", "for", "on", "at", "by", "with", "not",
             "this", "that", "be", "can", "will", "may", "should", "have"}
    topic_words = [
        w.strip(".,!?;:\"'()")
        for w in last_assistant.lower().split()
        if w.lower().strip(".,!?;:\"'()") not in _STOP and len(w) > 3
    ][:4]

    # Only prepend topic words that aren't already in the query
    query_words = set(query.lower().split())
    additions = [w for w in topic_words if w not in query_words]

    if additions:
        return " ".join(additions) + " " + query

    return query
