"""
ingestion/chunker.py

Splits extracted document text into overlapping chunks for embedding.

Sizes are measured in TOKENS of the embedding model, not words: all-MiniLM-L6-v2
only reads the first 256 tokens of a text (the reranker 512), so anything past that
was never embedded or scored. The contextual header is counted inside the budget.

Strategy:
  1. Split on paragraph boundaries (blank lines).
  2. Detect section headings — short lines without terminal punctuation
     (e.g. "4.2 Attendance Rules", "HOSTEL POLICIES") — and prepend them
     to the following paragraph so context is never lost.
  3. A unit that is still too long is split:
       - markdown tables → groups of rows, each repeating the table header row
       - prose → sentence boundaries; an over-long sentence → lines, then words
  4. Merge units greedily up to the token budget, keeping line breaks
     (tables stay tables).
  5. Overlap: carry the trailing whole sentences (up to `overlap_tokens`) into
     the next chunk — never starting mid-sentence.
  6. Prepend the contextual header '[Document: … | Category: …]' to every chunk.
"""

import re
from typing import Callable, List, Optional, Tuple


# Tokens reserved for the model's special tokens ([CLS] … [SEP]).
_SPECIAL_TOKENS = 2
# Merging sums per-unit counts; joining pieces can add a token or two. Keep a margin.
_MERGE_MARGIN = 0.95
# Drop chunks with fewer alphanumeric terms than this (unless it is the only one).
_MIN_TERMS = 3


def _approx_tokens(text: str) -> int:
    """Fallback when no tokenizer is supplied: ~1.3 WordPiece tokens per word/punct piece."""
    return int(len(re.findall(r"\w+|[^\w\s]", text or "")) * 1.3) + 1


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def chunk_text(
    text: str,
    max_tokens: int = 240,
    overlap_tokens: int = 30,
    context_header: Optional[str] = None,
    count_tokens: Optional[Callable[[str], int]] = None,
) -> List[str]:
    """
    Split `text` into chunks whose full embedded form (header + body + special
    tokens) is at most `max_tokens` tokens, with up to `overlap_tokens` of
    sentence-aligned overlap between consecutive chunks.

    `count_tokens(text) -> int` should count tokens WITHOUT special tokens, using the
    embedding model's tokenizer. Without it a word-based approximation is used.
    """
    if not text or not text.strip():
        return []

    # Form blanks ("__________", "..........") carry no meaning but cost dozens of
    # tokens each and can't be split; shorten them.
    text = re.sub(r"_{5,}", "____", text)
    text = re.sub(r"\.{5,}", "....", text)

    count = count_tokens or _approx_tokens
    header_cost = count(context_header) if context_header else 0
    budget = max(40, max_tokens - _SPECIAL_TOKENS - header_cost)
    merge_budget = int(budget * _MERGE_MARGIN)

    # Steps 1–2: paragraphs, with headings attached to the following paragraph
    headed_units: List[str] = []
    pending_heading: Optional[str] = None
    for para in _split_paragraphs(text):
        if _is_heading(para):
            pending_heading = (pending_heading + "\n" + para) if pending_heading else para
        else:
            if pending_heading:
                para = pending_heading + "\n" + para
                pending_heading = None
            headed_units.append(para)
    if pending_heading:
        headed_units.append(pending_heading)

    # Step 3: make every unit fit the budget
    units: List[Tuple[str, int]] = []
    for unit in headed_units:
        for piece in _fit_unit(unit, merge_budget, count):
            units.append((piece, count(piece)))

    # Steps 4–5: merge with sentence-aligned overlap
    bodies = _merge_into_chunks(units, merge_budget, overlap_tokens, count)

    # Safety net: per-piece counts don't always add up exactly (long "_____" form
    # lines, table pipes), so re-split anything that still exceeds the budget.
    bodies = [piece for b in bodies for piece in _enforce_budget(b, budget, count)]

    # Step 6: drop fragments with no real content (e.g. a stray "|---|"), add the header.
    # Short chunks are kept: a single fee-table row has few words but is the answer.
    kept = [b for b in bodies if len(re.findall(r"[A-Za-z0-9]{2,}", b)) >= _MIN_TERMS] or bodies[:1]
    if context_header:
        kept = [f"{context_header}\n\n{b}" for b in kept]
    return kept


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
    sentence_endings = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"‘’“”])")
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


def _is_table_line(line: str) -> bool:
    return line.lstrip().startswith("|")


def _is_table_separator(line: str) -> bool:
    """Markdown header separator row, e.g. |---|:---:|---|"""
    stripped = line.strip()
    return "---" in stripped and set(stripped) <= set("|-: ")


def _split_table(unit: str, budget: int, count: Callable[[str], int]) -> List[str]:
    """
    Split a unit containing a markdown table into row groups that fit the budget.
    Lines before the table (headings) and the table header row(s) are repeated at the
    top of every group, so each piece still says what its columns mean.
    """
    lines = unit.split("\n")
    first = next(i for i, l in enumerate(lines) if _is_table_line(l))
    prefix, table = lines[:first], lines[first:]

    # Header = rows up to and including the |---| separator (if it is in the first 3 rows)
    sep = next((i for i, l in enumerate(table[:3]) if _is_table_separator(l)), None)
    header_rows = table[: sep + 1] if sep is not None else table[:1]
    body_rows = table[len(header_rows):]

    repeat = "\n".join(prefix + header_rows)
    if count(repeat) > budget // 2:          # very wide header: don't repeat the prefix
        repeat = "\n".join(header_rows)
    if count(repeat) > budget // 2:          # still too wide: no repetition at all
        repeat = ""
    base = count(repeat) if repeat else 0

    def _emit(rows: List[str]) -> str:
        return "\n".join(([repeat] if repeat else []) + rows)

    pieces: List[str] = []
    current: List[str] = []
    used = base
    if not repeat:
        # Header too wide to repeat everywhere: still keep it once, at the start.
        header_text = "\n".join(prefix + header_rows)
        if count(header_text) <= budget:
            current, used = list(prefix + header_rows), count(header_text)
        else:
            pieces.extend(_split_long_text(header_text, budget, count))
    for row in body_rows:
        row_tokens = count(row)
        if row_tokens + base > budget:       # one giant row: split it as prose
            if current:
                pieces.append(_emit(current))
                current, used = [], base
            pieces.extend(_split_long_text(row, budget, count))
            continue
        if current and used + row_tokens > budget:
            pieces.append(_emit(current))
            current, used = [], base
        current.append(row)
        used += row_tokens
    if current:
        pieces.append(_emit(current))

    # Text after the table inside the same unit is not expected (tables are their own
    # paragraph in pymupdf4llm output), but never drop content if there is none here.
    if not pieces:
        pieces = _split_long_text(unit, budget, count)
    return pieces


def _split_long_text(text: str, budget: int, count: Callable[[str], int]) -> List[str]:
    """Sentences → lines → word windows, whichever first makes each piece fit."""
    out: List[str] = []
    for sent in _split_sentences(text) or [text]:
        if count(sent) <= budget:
            out.append(sent)
            continue
        for line in [l for l in sent.split("\n") if l.strip()]:
            if count(line) <= budget:
                out.append(line)
                continue
            current: List[str] = []
            for word in line.split():
                if current and count(" ".join(current + [word])) > budget:
                    out.append(" ".join(current))
                    current = []
                current.append(word)
            if current:
                out.append(" ".join(current))
    return out


def _fit_unit(unit: str, budget: int, count: Callable[[str], int]) -> List[str]:
    """Return the unit as-is if it fits, otherwise split it into pieces that fit."""
    if count(unit) <= budget:
        return [unit]
    if any(_is_table_line(l) for l in unit.split("\n")):
        return _split_table(unit, budget, count)
    return _split_long_text(unit, budget, count)


def _enforce_budget(text: str, budget: int, count: Callable[[str], int]) -> List[str]:
    """Return [text] if it fits; otherwise split on lines, then word windows."""
    if count(text) <= budget:
        return [text]
    out: List[str] = []
    current: List[str] = []
    for line in text.split("\n"):
        candidate = "\n".join(current + [line])
        if current and count(candidate) > budget:
            out.append("\n".join(current))
            current = []
        if count(line) > budget:
            if current:
                out.append("\n".join(current))
                current = []
            words: List[str] = []
            for word in line.split():
                if words and count(" ".join(words + [word])) > budget:
                    out.append(" ".join(words))
                    words = []
                words.append(word)
            if words:
                out.append(" ".join(words))
            continue
        current.append(line)
    if current:
        out.append("\n".join(current))
    return [o for o in out if o.strip()]


def _overlap_tail(text: str, overlap_tokens: int, count: Callable[[str], int]) -> str:
    """
    Trailing whole sentences of `text` totalling at most `overlap_tokens`.
    Table rows are never carried over (a row without its header is noise).
    """
    if overlap_tokens <= 0 or not text:
        return ""
    last_block = text.split("\n")[-1]
    if _is_table_line(last_block):
        return ""
    tail: List[str] = []
    used = 0
    for sent in reversed(_split_sentences(last_block)):
        tokens = count(sent)
        if used + tokens > overlap_tokens:
            break
        tail.insert(0, sent)
        used += tokens
    return " ".join(tail)


def _merge_into_chunks(
    units: List[Tuple[str, int]],
    budget: int,
    overlap_tokens: int,
    count: Callable[[str], int],
) -> List[str]:
    """
    Greedily merge (text, tokens) units into chunks of at most `budget` tokens,
    joined by blank lines. When a chunk is flushed, its trailing sentences (up to
    `overlap_tokens`) start the next chunk, if they leave room for the next unit.
    """
    chunks: List[str] = []
    parts: List[str] = []
    used = 0
    has_new = False                          # chunk holds content beyond the carried overlap

    for text, tokens in units:
        if parts and used + tokens > budget:
            chunks.append("\n\n".join(parts))
            carry = _overlap_tail(parts[-1], overlap_tokens, count)
            carry_tokens = count(carry) if carry else 0
            if carry and carry_tokens + tokens <= budget:
                parts, used = [carry], carry_tokens
            else:
                parts, used = [], 0
            has_new = False
        parts.append(text)
        used += tokens
        has_new = True

    if parts and has_new:
        chunks.append("\n\n".join(parts))
    return chunks
