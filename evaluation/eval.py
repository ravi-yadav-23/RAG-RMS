"""
evaluation/eval.py

Evaluation harness for the RAG chatbot.

Metrics:
  - answer_rate:          % of questions that got an answer (not escalated)
  - escalation_accuracy:  % of cases where escalate matched should_escalate
  - keyword_hit:          % of answers containing at least one expected keyword
  - citation_present:     % of answers that include a **Sources:** block
  - retrieval_hit@k:      % of cases where at least one retrieved chunk is
                          from an expected source category
  - avg_latency:          average time (seconds) per question

Per-category breakdown is printed for all metrics.

Usage:
    python evaluation/eval.py [--top_k 8] [--category academic]
"""

import sys
import time
import json
import argparse
import traceback
from pathlib import Path
from collections import defaultdict

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.llm import ask
from rag.retriever import retrieve


# ─────────────────────────────────────────────────────────────────────────────
# Result collection
# ─────────────────────────────────────────────────────────────────────────────

class EvalResult:
    def __init__(self, q: dict):
        self.q          = q
        self.answer     = ""
        self.confidence = "low"
        self.escalated  = True
        self.sources    = []
        self.chunks     = []
        self.latency    = 0.0
        self.error      = None

        # Derived metrics (computed after run)
        self.escalation_correct: bool = False
        self.keyword_hit:        bool = False
        self.forbidden_hit:      bool = False
        self.forbidden_matches:  list[str] = []
        self.citation_present:   bool = False
        self.retrieval_hit:      bool = False


# ─────────────────────────────────────────────────────────────────────────────
# Main evaluation
# ─────────────────────────────────────────────────────────────────────────────

def run_evaluation(
    questions: list[dict],
    category_filter: str | None = None,
    top_k: int = 8,
) -> list[EvalResult]:
    if category_filter:
        questions = [q for q in questions if q.get("category") == category_filter]

    print(f"\n{'='*60}")
    print(f"  RAG Evaluation — {len(questions)} questions")
    if category_filter:
        print(f"  Category filter: {category_filter}")
    print(f"{'='*60}\n")

    results = []

    for i, q in enumerate(questions, 1):
        print(f"[{i:2d}/{len(questions)}] ({q.get('category', ''):<12} / {q.get('difficulty', ''):<12}) {q['question'][:60]}")
        result = EvalResult(q)

        # ── Pre-retrieval: get chunks for retrieval_hit metric ──────────────
        try:
            retrieval_chunks = retrieve(q["question"], top_k=top_k)
            result.chunks = retrieval_chunks
        except Exception:
            result.chunks = []

        # ── Run full RAG pipeline ───────────────────────────────────────────
        t0 = time.perf_counter()
        try:
            out = ask(query=q["question"], history=[])
            result.answer     = out.get("answer", "")
            result.confidence = out.get("confidence", "low")
            result.escalated  = out.get("escalate", True)
            result.sources    = out.get("sources", [])
            result.error      = None
        except Exception as exc:
            result.error     = str(exc)
            result.escalated = True
            traceback.print_exc()

        result.latency = time.perf_counter() - t0

        # ── Compute metrics ─────────────────────────────────────────────────
        _compute_metrics(result)
        _print_result(result)
        results.append(result)

        # Rate-limit buffer for Free Tier RPM quota
        time.sleep(2.5)

    return results


def _compute_metrics(result: EvalResult):
    q = result.q
    answer_lower = result.answer.lower()

    # Escalation correctness
    result.escalation_correct = (result.escalated == q["should_escalate"])

    # Forbidden keywords check (negative regression test)
    forbidden_kw = q.get("forbidden_keywords", [])
    if forbidden_kw:
        result.forbidden_matches = [fkw for fkw in forbidden_kw if fkw.lower() in answer_lower]
        result.forbidden_hit = len(result.forbidden_matches) > 0

    # Keyword hit (at least one expected keyword appears in answer AND no forbidden keywords hit)
    expected_kw = q.get("expected_keywords", [])
    if expected_kw:
        has_expected = any(kw.lower() in answer_lower for kw in expected_kw)
        result.keyword_hit = has_expected and not result.forbidden_hit
    else:
        # No keywords to check — if should_escalate, check we actually escalated
        result.keyword_hit = (q["should_escalate"] and result.escalated) and not result.forbidden_hit

    # Citation present (answer contains a **Sources:** block)
    result.citation_present = (
        "**sources:**" in answer_lower or
        "sources:" in answer_lower
    )

    # Retrieval hit@k — at least one chunk from the expected source category
    expected_sources = [s.lower() for s in q.get("expected_source_contains", [])]
    if expected_sources and result.chunks:
        for chunk in result.chunks:
            doc_name = chunk.get("doc_name", "").lower()
            category = chunk.get("category", "").lower()
            if any(exp in doc_name or exp in category for exp in expected_sources):
                result.retrieval_hit = True
                break
    elif not expected_sources:
        # Out-of-scope questions don't need retrieval hit
        result.retrieval_hit = True


def _print_result(result: EvalResult):
    q = result.q
    status_icons = {
        "escalation_correct": "✅" if result.escalation_correct else "❌",
        "keyword_hit":        "✅" if result.keyword_hit else "⚠️",
        "citation":           "📎" if result.citation_present else "—",
        "retrieval":          "🎯" if result.retrieval_hit else "❌",
    }
    print(
        f"     esc:{status_icons['escalation_correct']}  "
        f"kw:{status_icons['keyword_hit']}  "
        f"cite:{status_icons['citation']}  "
        f"ret:{status_icons['retrieval']}  "
        f"conf:{result.confidence}  "
        f"time:{result.latency:.1f}s"
    )
    if result.error:
        print(f"     ERROR: {result.error}")


# ─────────────────────────────────────────────────────────────────────────────
# Report generation
# ─────────────────────────────────────────────────────────────────────────────

def generate_report(results: list[EvalResult]):
    if not results:
        print("No results to report.")
        return

    # Overall
    n = len(results)
    def pct(count): return f"{100 * count / n:.0f}%"

    esc_correct     = sum(1 for r in results if r.escalation_correct)
    kw_hits         = sum(1 for r in results if r.keyword_hit)
    cite_hits       = sum(1 for r in results if r.citation_present and not r.q["should_escalate"])
    ret_hits        = sum(1 for r in results if r.retrieval_hit)
    answered        = sum(1 for r in results if not r.escalated)
    avg_latency     = sum(r.latency for r in results) / n

    print(f"\n{'='*60}")
    print("  OVERALL RESULTS")
    print(f"{'='*60}")
    print(f"  Total questions:       {n}")
    print(f"  Answered (no escalate): {answered} / {n}  ({pct(answered)})")
    print(f"  Escalation accuracy:   {esc_correct} / {n}  ({pct(esc_correct)})")
    print(f"  Keyword hit:           {kw_hits} / {n}  ({pct(kw_hits)})")
    print(f"  Citation present:      {cite_hits} / {answered}  (of answered)")
    print(f"  Retrieval hit@k:       {ret_hits} / {n}  ({pct(ret_hits)})")
    print(f"  Avg latency:           {avg_latency:.2f}s")

    # Per-category
    by_category: dict[str, list[EvalResult]] = defaultdict(list)
    for r in results:
        by_category[r.q["category"]].append(r)

    print(f"\n{'='*60}")
    print("  PER-CATEGORY BREAKDOWN")
    print(f"{'='*60}")
    print(f"  {'Category':<14} {'N':>4} {'Esc✅':>6} {'KW✅':>6} {'Cite':>5} {'Ret':>5} {'Lat':>6}")
    print(f"  {'-'*55}")
    for cat, cat_results in sorted(by_category.items()):
        cn = len(cat_results)
        c_esc  = sum(1 for r in cat_results if r.escalation_correct)
        c_kw   = sum(1 for r in cat_results if r.keyword_hit)
        c_cite = sum(1 for r in cat_results if r.citation_present)
        c_ret  = sum(1 for r in cat_results if r.retrieval_hit)
        c_lat  = sum(r.latency for r in cat_results) / cn
        print(
            f"  {cat:<14} {cn:>4} "
            f"{c_esc:>3}/{cn}  "
            f"{c_kw:>3}/{cn}  "
            f"{c_cite:>3}/{cn}  "
            f"{c_ret:>3}/{cn}  "
            f"{c_lat:>5.1f}s"
        )

    # Per-difficulty
    by_difficulty: dict[str, list[EvalResult]] = defaultdict(list)
    for r in results:
        by_difficulty[r.q.get("difficulty", "unknown")].append(r)

    print(f"\n{'='*60}")
    print("  PER-DIFFICULTY BREAKDOWN")
    print(f"{'='*60}")
    for diff, diff_results in sorted(by_difficulty.items()):
        dn = len(diff_results)
        d_esc = sum(1 for r in diff_results if r.escalation_correct)
        d_kw  = sum(1 for r in diff_results if r.keyword_hit)
        print(f"  {diff:<14} {dn:>3} questions | esc✅ {d_esc}/{dn} | kw✅ {d_kw}/{dn}")

    # Failed cases
    failed = [r for r in results if not r.escalation_correct or not r.keyword_hit]
    if failed:
        print(f"\n{'='*60}")
        print(f"  FAILED CASES ({len(failed)})")
        print(f"{'='*60}")
        for r in failed:
            flags = []
            if not r.escalation_correct:
                flags.append(f"escalation wrong (got={r.escalated}, expected={r.q['should_escalate']})")
            if r.forbidden_hit:
                flags.append(f"forbidden keyword hit: {r.forbidden_matches}")
            elif not r.keyword_hit:
                flags.append(f"keyword miss (expected={r.q.get('expected_keywords', [])})")
            print(f"\n  [{r.q['id']}] {r.q['question'][:60]}")
            for flag in flags:
                print(f"    ⚠ {flag}")
            print(f"    Answer snippet: {r.answer[:120].replace(chr(10), ' ')}")

    print(f"\n{'='*60}\n")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate the RAG chatbot")
    parser.add_argument("--top_k",    type=int,   default=8,    help="Retrieval top-k")
    parser.add_argument("--category", type=str,   default=None, help="Filter by category")
    parser.add_argument("--output",   type=str,   default=None, help="Save results to JSON file")
    args = parser.parse_args()

    questions_file = Path(__file__).parent / "test_questions.json"
    with open(questions_file, encoding="utf-8") as f:
        questions = json.load(f)

    results = run_evaluation(questions, category_filter=args.category, top_k=args.top_k)
    generate_report(results)

    if args.output:
        output_data = []
        for r in results:
            output_data.append({
                "id":                 r.q["id"],
                "question":           r.q["question"],
                "category":           r.q["category"],
                "difficulty":         r.q.get("difficulty"),
                "answer":             r.answer,
                "confidence":         r.confidence,
                "escalated":          r.escalated,
                "sources":            r.sources,
                "escalation_correct": r.escalation_correct,
                "keyword_hit":        r.keyword_hit,
                "citation_present":   r.citation_present,
                "retrieval_hit":      r.retrieval_hit,
                "latency":            round(r.latency, 3),
                "error":              r.error,
            })
        output_path = Path(args.output)
        output_path.write_text(json.dumps(output_data, indent=2, ensure_ascii=False))
        print(f"Results saved to {output_path}")
