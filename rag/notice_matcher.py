"""
rag/notice_matcher.py — Match a student's query against live campus notices.

Used in three places, so all of them agree:
  1. Live banner while the student types        (POST /api/notices/match)
  2. RMS preflight AI prompt                     (api/routes/classify.py)
  3. Chatbot search tool results                 (rag/llm.py)

How matching works
------------------
Plain substring matching produced false positives ("career" matched "Care",
"electricity" matched "City", any mention of "hostel" matched the mess-rebate
notice). This matcher instead:

  • Normalises text to lowercase words ("(DL)" -> "dl", "Wi-Fi" -> "wi fi") and
    matches whole words/phrases only.
  • Maps words to CONCEPTS through a small campus lexicon ("dl" == "duty leave",
    "bus" == "shuttle"). Words that are not in the lexicon never match, so
    generic words like "campus", "certificate", "student" can't trigger a notice.
  • Scores each notice:
        strong concept in the notice title or admin keywords   -> 3
        strong concept only in the summary / details           -> 2
        weak concept anywhere (e.g. "exam", "fee", "hostel")   -> 1
    Weak concepts alone can never reach the banner threshold.
  • Never matches safety reports (ragging, harassment, theft, threats, medical
    emergencies): those must always reach a human, never a "no RMS needed" banner.

Admins can add `keywords` to a notice; each keyword counts as a title-level
strong match (and inherits lexicon synonyms, so keyword "DL" also matches
"duty leave").
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

# Score thresholds
BANNER_MIN_SCORE = 3   # show "related active notice" banner to the student
AI_MIN_SCORE = 2       # pass the notice to the AI, which judges relevance itself

_STRONG, _WEAK = "strong", "weak"

# concept -> (strength, phrases). Phrases are written in normalised form.
_LEXICON: dict[str, tuple[str, list[str]]] = {
    "duty leave":    (_STRONG, ["duty leave", "dl", "dls", "od"]),
    "wi-fi":         (_STRONG, ["wifi", "wi fi", "wireless", "lpu student", "captive portal",
                                "mac binding", "access point"]),
    "date sheet":    (_STRONG, ["date sheet", "datesheet", "exam clash", "exam schedule"]),
    "nptel":         (_STRONG, ["nptel", "swayam"]),
    "re-evaluation": (_STRONG, ["re evaluation", "reevaluation", "re evaluate", "scrutiny",
                                "rechecking", "re checking", "re check"]),
    "reappear":      (_STRONG, ["reappear", "re appear"]),
    "late fee":      (_STRONG, ["late fee", "late fine", "penalty"]),
    "scholarship":   (_STRONG, ["scholarship", "lpunest"]),
    "loan":          (_STRONG, ["loan", "education loan", "bank loan", "demand letter"]),
    "mess rebate":   (_STRONG, ["mess rebate", "rebate"]),
    "gate pass":     (_STRONG, ["gate pass", "gatepass", "hostel leave", "night out"]),
    "geyser":        (_STRONG, ["geyser", "hot water"]),
    "pest control":  (_STRONG, ["pest", "pest control", "cockroach", "bed bug", "rat"]),
    "shuttle":       (_STRONG, ["shuttle", "bus", "buses", "transport", "transportation"]),
    "attendance":    (_WEAK,   ["attendance", "attendence", "attandance"]),
    "internet":      (_WEAK,   ["internet", "network", "connectivity"]),
    "exam":          (_WEAK,   ["exam", "examination", "ete", "end term", "mte", "mid term"]),
    "clash":         (_WEAK,   ["clash", "clashes", "clashing"]),
    "result":        (_WEAK,   ["result", "grade card", "marks"]),
    "fee":           (_WEAK,   ["fee", "fees", "tuition", "payment"]),
    "mess":          (_WEAK,   ["mess", "food", "khana", "canteen"]),
    "hostel":        (_WEAK,   ["hostel", "bh", "gh"]),
    "timing":        (_WEAK,   ["timing", "timings", "schedule"]),
    "refund":        (_WEAK,   ["refund"]),
}

# Safety reports must never be told "no RMS needed".
_SAFETY_PATTERN = re.compile(
    r"\b(ragg\w*|harass\w*|bully\w*|molest\w*|stalk\w*|assault\w*|abus\w*|threat\w*|"
    r"eve\s*teas\w*|theft|thief|stolen|steal\w*|fight\w*|violence|suicid\w*|self\s*harm|"
    r"emergency|ambulance|injur\w*|unsafe)\b",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    """Lowercase, turn every non-alphanumeric run into one space, pad with spaces."""
    return " " + re.sub(r"[^a-z0-9%]+", " ", (text or "").lower()).strip() + " "


def _phrase_in(phrase: str, norm_text: str) -> bool:
    """Whole-word/phrase match, tolerating a plural 's' / 'es'."""
    return any(f" {phrase}{suffix} " in norm_text for suffix in ("", "s", "es"))


def _concepts_in(norm_text: str) -> dict[str, str]:
    """Return {concept: matched_phrase} for every lexicon concept present in the text."""
    found = {}
    for concept, (_, phrases) in _LEXICON.items():
        for p in phrases:
            if _phrase_in(p, norm_text):
                found[concept] = p
                break
    return found


def is_safety_report(text: str) -> bool:
    return bool(_SAFETY_PATTERN.search(text or ""))


def score_notice(query_concepts: dict[str, str], norm_query: str, notice: dict) -> tuple[int, list[str]]:
    """Score one notice against an already-normalised query. Returns (score, matched_terms)."""
    title_norm = normalize(notice.get("title", ""))
    body_norm = normalize(f"{notice.get('summary', '')} {notice.get('content', '')}")

    # Admin keywords: lexicon synonyms are inherited; unknown keywords match literally.
    keyword_concepts: set[str] = set()
    literal_keywords: list[str] = []
    for kw in notice.get("keywords") or []:
        kw_norm = normalize(kw)
        hits = _concepts_in(kw_norm)
        keyword_concepts.update(hits)
        # A keyword that only contains broad (weak) words — "CA marks", "fee payment" —
        # must still count as an exact phrase, otherwise it degrades to the weak word.
        if kw_norm.strip() and not any(_LEXICON[c][0] == _STRONG for c in hits):
            literal_keywords.append(kw_norm.strip())

    title_concepts = set(_concepts_in(title_norm)) | keyword_concepts
    body_concepts = set(_concepts_in(body_norm))

    score, matched = 0, []
    for concept, phrase in query_concepts.items():
        strength = _LEXICON[concept][0]
        if concept in title_concepts:
            pts = 3 if strength == _STRONG else 1
        elif concept in body_concepts:
            pts = 2 if strength == _STRONG else 1
        else:
            continue
        score += pts
        matched.append(phrase)

    for kw in literal_keywords:
        if _phrase_in(kw, norm_query):
            score += 3
            matched.append(kw)

    return score, matched


def match_notices(
    text: str,
    notices: Iterable[dict],
    min_score: int = BANNER_MIN_SCORE,
    limit: int = 1,
    require_intercept: bool = False,
) -> list[dict]:
    """
    Rank live notices for a student's text.

    `notices` must already be filtered to live (active + unexpired) notices.
    Returns copies of the notices with `match_score` and `matched_terms` added,
    best first. Returns [] for safety reports.
    """
    if not text or len(text.strip()) < 3 or is_safety_report(text):
        return []

    norm_query = normalize(text)
    query_concepts = _concepts_in(norm_query)
    priority_rank = {"urgent": 0, "important": 1, "info": 2}

    scored = []
    for n in notices:
        if require_intercept and not n.get("intercept_rms"):
            continue
        score, matched = score_notice(query_concepts, norm_query, n)
        if score >= min_score:
            scored.append({**n, "match_score": score, "matched_terms": matched})

    scored.sort(key=lambda n: (-n["match_score"], priority_rank.get(str(n.get("priority", "info")).lower(), 3)))
    return scored[:limit]


def best_banner_notice(text: str, notices: Iterable[dict]) -> Optional[dict]:
    """The single notice (if any) strong enough to show as a banner while the student types."""
    hits = match_notices(text, notices, min_score=BANNER_MIN_SCORE, limit=1, require_intercept=True)
    return hits[0] if hits else None


def related_notices(
    text: str,
    notices: Iterable[dict],
    exclude_ids: Iterable[str] = (),
    limit: int = 3,
) -> list[dict]:
    """
    Lighter "notices about this topic" list shown under the typing banner.

    A notice is related when a topic word from the student's text (weak ones too,
    e.g. "attendance", "fee", "exam") appears in the notice TITLE or admin keywords,
    the same way the notice-board search finds it. Body-only mentions don't count.
    Unlike the banner this doesn't claim the notice solves the issue, so a single
    broad word is enough. Safety reports get nothing.
    """
    if not text or len(text.strip()) < 3 or is_safety_report(text):
        return []

    norm_query = normalize(text)
    query_concepts = _concepts_in(norm_query)
    excluded = set(exclude_ids)
    priority_rank = {"urgent": 0, "important": 1, "info": 2}

    hits = []
    for n in notices:
        if n.get("id") in excluded:
            continue
        title_concepts = set(_concepts_in(normalize(n.get("title", ""))))
        matched = []
        for kw in n.get("keywords") or []:
            kw_norm = normalize(kw)
            title_concepts.update(_concepts_in(kw_norm))
            if kw_norm.strip() and _phrase_in(kw_norm.strip(), norm_query):
                matched.append(kw_norm.strip())
        # Show the topic name ("hostel"), not the raw abbreviation the student typed ("bh").
        matched += [c for c in query_concepts if c in title_concepts and c not in matched]
        if matched:
            hits.append({**n, "matched_terms": matched})

    hits.sort(key=lambda n: (-len(n["matched_terms"]), priority_rank.get(str(n.get("priority", "info")).lower(), 3)))
    return hits[:limit]


def format_notices_for_prompt(notices: list[dict]) -> str:
    """Render notices as a context block for the LLM."""
    if not notices:
        return "No active campus notices relate to this query."
    parts = []
    for n in notices:
        expiry = n.get("expires_at") or "no expiry"
        parts.append(
            f"[Campus Notice id={n.get('id')} | Title: {n.get('title')} | Priority: {n.get('priority')} | "
            f"Valid until: {expiry} | Affected: {n.get('affected_audience') or n.get('target_audience') or 'All Students'}]\n"
            f"Summary: {n.get('summary', '')}\n"
            f"Details: {n.get('content', '')}"
        )
    return "\n\n".join(parts)
