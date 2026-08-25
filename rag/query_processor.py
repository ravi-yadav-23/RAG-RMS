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


# Distinctive Hinglish tokens to gate activation of the full replacement table
_HINGLISH_DETECTION_WORDS = {
    "karna", "krna", "kaise", "kya", "nahi", "nhi", "kab", "kahan", "kyun",
    "meri", "mera", "hmara", "hai", "hain", "hoti", "hoga", "hogi",
    "milegi", "milega", "bharna", "jama", "pata", "batao", "kuch", "jaldi",
    "scene", "chahiye", "mein"
}


def _is_hinglish_present(text_lower: str) -> bool:
    """Check if text contains distinctive Hinglish words or multi-word Hinglish phrases."""
    # Check multi-word Hinglish phrases first
    for phrase in ("kya hai", "kaise kare", "kya hoga", "short hai", "nhi mili", "nahi mili"):
        if phrase in text_lower:
            return True
    words = set(re.findall(r"\b[a-z]+\b", text_lower))
    return bool(words & _HINGLISH_DETECTION_WORDS)


def preprocess_query(
    query: str,
    history: Optional[list[dict]] = None,
) -> str:
    """
    Normalize a student query for retrieval.

    Steps:
      1. Strip & collapse whitespace
      2. Apply Hinglish → English pattern replacements (if Hinglish markers detected)
      3. Correct common university spelling mistakes
      4. If query is very short (< 4 words), attempt context expansion
         using the most recent turn in conversation history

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
    lowered = text.lower()

    # ── Step 2: Hinglish normalization (gated) ─────────────────────────────
    if _is_hinglish_present(lowered):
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


def generate_step_back_query(query: str) -> str:
    """
    Universal Step-Back Query Generator (Google DeepMind / SOTA RAG Pattern).

    Transforms specific, concrete student situations (e.g., 'top 1500 in Google Big Code',
    'semi-finals in zonal badminton', 'flight at 6pm can I leave hostel') into abstract,
    high-level policy concepts that match governing institutional rules across 1000+ docs.

    Works purely through semantic concept mapping without hardcoding document-specific rules.
    """
    clean = preprocess_query(query)

    # 1. Abstract specific ranking, rounds, scores, and quantities
    abstract = re.sub(r"\b(top\s*\d+|\d+\s*rounds?|round\s*\d+|\d+(st|nd|rd|th)?|rank\s*\d+|scored?\s*\d+%?)\b", " position rank score round ", clean, flags=re.IGNORECASE)

    # 2. Abstract specific conversational pronouns and auxiliary verbs
    abstract = re.sub(r"\b(i|my|me|we|our|you|he|she|they|can|could|would|get|got|attended|participated|cleared|came|in|any|will|am|have|did)\b", " ", abstract, flags=re.IGNORECASE)

    # 3. Detect broad intent domains and append universal governing concept keywords
    domain_tags = []
    lowered = clean.lower()

    if any(w in lowered for w in ["code", "coding", "hackathon", "competition", "contest", "event", "event", "round", "rank", "won", "winner", "prize"]):
        domain_tags.append("technical competition hackathon event participation position academic benefit grade upgradation eligibility criteria")

    if any(w in lowered for w in ["cgpa", "marks", "grade", "pass", "fail", "reappear", "backlog", "attendance", "shortage", "detained"]):
        domain_tags.append("academic regulations grading criteria attendance relaxation eligibility rules")

    if any(w in lowered for w in ["leave", "gate", "hostel", "curfew", "warden", "night", "entry", "exit", "timing"]):
        domain_tags.append("hostel rules leave permission entry exit gate timing regulations")

    if any(w in lowered for w in ["internship", "stipend", "project", "research", "patent", "publication"]):
        domain_tags.append("internship project course equivalence credit transfer evaluation benefit")

    if any(w in lowered for w in ["fee", "dues", "scholarship", "refund", "concession", "waiver"]):
        domain_tags.append("fee structure scholarship waiver financial guidelines")

    abstract_clean = " ".join(abstract.split())
    tags_clean = " ".join(domain_tags)

    if tags_clean:
        return f"{abstract_clean} {tags_clean}".strip()
    return abstract_clean


# ─────────────────────────────────────────────────────────────────────────────
# Private helpers
# ─────────────────────────────────────────────────────────────────────────────

def _expand_short_query(query: str, history: list[dict]) -> str:
    """
    Expand a short/ambiguous query using the most recent assistant turn.
    """
    last_assistant = None
    for turn in reversed(history):
        if turn.get("role") == "assistant" or turn.get("role") == "model":
            last_assistant = turn.get("content", "")
            break

    if not last_assistant:
        return query

    _STOP = {"the", "a", "an", "is", "are", "was", "i", "you", "it", "of",
             "to", "in", "and", "or", "for", "on", "at", "by", "with", "not",
             "this", "that", "be", "can", "will", "may", "should", "have"}
    topic_words = [
        w.strip(".,!?;:\"'()")
        for w in last_assistant.lower().split()
        if w.lower().strip(".,!?;:\"'()") not in _STOP and len(w) > 3
    ][:4]

    query_words = set(query.lower().split())
    additions = [w for w in topic_words if w not in query_words]

    if additions:
        return " ".join(additions) + " " + query

    return query

