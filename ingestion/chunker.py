"""
ingestion/chunker.py

Splits extracted document text into overlapping chunks for embedding.

Strategy:
  1. Split on paragraph boundaries (\\n\\n) first.
  2. Detect section headings — short lines without terminal punctuation
     (e.g. "4.2 Attendance Rules", "HOSTEL POLICIES") — and prepend them
     to the following chunk so context is never lost.
  3. If a paragraph is too long, split on sentence boundaries.
  4. Merge small atomic units into chunks up to chunk_size words.
  5. Overlap slides back to the nearest sentence boundary within the
     overlap window — never starts mid-sentence.
"""

import re
from typing import List, Optional


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def chunk_text(
    text: str,
    chunk_size: int = 500,
    chunk_overlap: int = 100,
    context_header: Optional[str] = None,
) -> List[str]:
    """
    Split `text` into chunks of approximately `chunk_size` words
    with `chunk_overlap` words of sentence-boundary-aligned overlap.

    Optionally prepends `context_header` (e.g. '[Doc: Academic Policy | Category: Academic]')
    to each chunk to implement Anthropic-style Contextual Retrieval.

    Returns a list of non-empty string chunks (each ≥ 20 words of new content).
    """
    if not text or not text.strip():
        return []

    # Step 1: Split into paragraphs
    paragraphs = _split_paragraphs(text)

    # Step 2: Detect headings; prepend each heading to the paragraph that
    #         follows it so retrieval never gets a heading without its content.
    headed_units: List[str] = []
    pending_heading: Optional[str] = None

    for para in paragraphs:
        if _is_heading(para):
            # Accumulate headings (there can be sub-headings stacked)
            pending_heading = (pending_heading + "\n" + para) if pending_heading else para
        else:
            if pending_heading:
                para = pending_heading + "\n" + para
                pending_heading = None
            headed_units.append(para)

    # Flush any trailing heading
    if pending_heading:
        headed_units.append(pending_heading)

    # Step 3: Split long paragraphs on sentence boundaries
    atomic_units: List[str] = []
    for unit in headed_units:
        if _word_count(unit) > chunk_size:
            atomic_units.extend(_split_sentences(unit))
        else:
            atomic_units.append(unit)

    # Step 4: Merge into chunks with sentence-boundary overlap
    chunks = _merge_into_chunks(atomic_units, chunk_size, chunk_overlap)

    # Step 5: Filter — require ≥ 20 words of actual new content
    #         (not just overlap carry-over)
    filtered = []
    for c in chunks:
        c_clean = c.strip()
        if _word_count(c_clean) >= 20:
            if context_header:
                c_clean = f"{context_header}\n\n{c_clean}"
            filtered.append(c_clean)

    return filtered



# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _split_paragraphs(text: str) -> List[str]:
    """Split on one or more blank lines; discard empty results."""
    parts = re.split(r"\n{2,}", text)
    return [p.strip() for p in parts if p.strip()]


def _split_sentences(text: str) -> List[str]:
    """
    Split on sentence-ending punctuation followed by whitespace + capital letter.

    Handles common Indian English / academic abbreviations so we don't
    split on: Dr., Sr., No., Sec., Cl., Fig., Ref., e.g., i.e., etc.
    Also avoids splitting on decimal numbers like 4.2, 75.5.
    """
    # Protect known abbreviations and decimal numbers with a placeholder
    _ABBREV = re.compile(
        r"\b(Dr|Sr|Jr|Mr|Mrs|Ms|Prof|Sec|Cl|No|Fig|Ref|Dept|Govt|Univ|"
        r"e\.g|i\.e|etc|viz|approx|max|min|avg|pg|pp|vol|ch|vs|St)\.",
        re.IGNORECASE,
    )
    _DECIMAL = re.compile(r"(\d+)\.(\d+)")

    protected = _ABBREV.sub(lambda m: m.group(0).replace(".", "<!DOT!>"), text)
    protected = _DECIMAL.sub(lambda m: m.group(1) + "<!DOT!>" + m.group(2), protected)

    # Split on . ! ? followed by whitespace + uppercase
    sentence_endings = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"\u2018\u2019\u201c\u201d])")
    raw_sentences = sentence_endings.split(protected)

    # Restore placeholders and clean up
    sentences = [s.replace("<!DOT!>", ".").strip() for s in raw_sentences if s.strip()]
    return sentences


def _is_heading(text: str) -> bool:
    """
    Return True if this paragraph looks like a section heading rather than body text.

    Heuristics:
    - ≤ 12 words
    - Does NOT end with sentence-terminal punctuation (. , ; :)
    - Is either ALL CAPS, Title Case, or matches a numbered-section pattern
    """
    stripped = text.strip()
    words = stripped.split()

    if not words or len(words) > 12:
        return False

    # Must not end with a comma or be a list item
    if stripped.endswith(","):
        return False

    # Numbered heading: "4.2 Attendance Policy" or "Section 3:" or "RULE 5."
    if re.match(r"^(\d+\.)+\d*\s+\w", stripped):
        return True
    if re.match(r"^(Section|Rule|Clause|Schedule|Annexure|Appendix)\s+[\dA-Za-z]", stripped, re.IGNORECASE):
        return True

    # All caps heading (common in university policy docs)
    if stripped.upper() == stripped and len(words) >= 2:
        return True

    # Title case with no terminal punctuation
    if stripped.istitle() and not stripped[-1] in ".!?":
        return True

    return False


def _word_count(text: str) -> int:
    return len(text.split())


def _find_sentence_boundary_overlap(words: List[str], overlap: int) -> List[str]:
    """
    Given the full word list of a chunk, return the words that should carry
    over as overlap into the next chunk — always starting at a sentence boundary.

    If the overlap window contains no sentence boundary, return the whole window
    (better than losing the context).
    """
    if not words or overlap <= 0:
        return []

    overlap_words = words[-overlap:]
    overlap_text = " ".join(overlap_words)

    sentences = _split_sentences(overlap_text)
    if len(sentences) <= 1:
        # Only one sentence (or none) in the window — take it all
        return overlap_words

    # Drop the first (potentially partial) sentence; keep the rest
    clean_carry = " ".join(sentences[1:])
    result = clean_carry.split()
    # Safety: if stripping the partial sentence leaves nothing, return full window
    return result if result else overlap_words


def _merge_into_chunks(
    units: List[str],
    chunk_size: int,
    overlap: int,
) -> List[str]:
    """
    Greedily merge atomic text units into chunks of ≤ chunk_size words.
    When a chunk is full:
      1. Flush it.
      2. Roll the overlap back to the nearest sentence boundary within the
         last `overlap` words — so the next chunk never starts mid-sentence.
    """
    chunks: List[str] = []
    current_words: List[str] = []

    for unit in units:
        unit_words = unit.split()

        # Would adding this unit overflow the current chunk?
        if current_words and len(current_words) + len(unit_words) > chunk_size:
            chunks.append(" ".join(current_words))
            # Slide back to a clean sentence start
            current_words = _find_sentence_boundary_overlap(current_words, overlap)

        current_words.extend(unit_words)

    # Flush the final chunk
    if current_words:
        chunks.append(" ".join(current_words))

    return chunks
