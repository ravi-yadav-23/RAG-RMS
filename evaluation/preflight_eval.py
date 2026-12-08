"""
evaluation/preflight_eval.py — RMS preflight routing regression check.

Runs rag.classifier.classify_and_answer (the RMS form's AI step) over
evaluation/preflight_category_test.json and reports how often the student is
routed to the right office (master > category > sub-category), plus fallbacks,
manual-selection cases, confidence and cited sources.

Uses Gemini (one request per case). Requests are spaced by --delay seconds to stay
under per-minute limits; with several keys in GEMINI_API_KEYS a smaller delay is fine.

    python -m evaluation.preflight_eval
    python -m evaluation.preflight_eval --delay 1 --verbose
    python -m evaluation.preflight_eval --only 3,26 --json results.json
"""

import argparse
import json
import logging
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.WARNING)

from rag.classifier import classify_and_answer  # noqa: E402

_TEST_FILE = Path(__file__).with_name("preflight_category_test.json")


def _norm(s: str) -> str:
    return (s or "").strip().lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between requests (default 4)")
    ap.add_argument("--only", type=str, default="", help="comma-separated case ids to run")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", type=str, default="")
    args = ap.parse_args()

    cases = json.loads(_TEST_FILE.read_text(encoding="utf-8"))["cases"]
    if args.only:
        wanted = {int(x) for x in args.only.split(",") if x.strip()}
        cases = [c for c in cases if c["id"] in wanted]

    rows = []
    for i, case in enumerate(cases):
        if i:
            time.sleep(args.delay)
        t0 = time.time()
        r = classify_and_answer(case["subject"], case["description"])
        dt = time.time() - t0
        got, exp = r["category"], case["expected"]
        master_ok = _norm(got["master_category"]) in map(_norm, exp["master"])
        cat_ok = master_ok and _norm(got["category"]) in map(_norm, exp["category"])
        full_ok = cat_ok and _norm(got["sub_category"]) in map(_norm, exp["sub"])
        row = {
            "id": case["id"], "lang": case.get("lang", ""),
            "master_ok": master_ok, "category_ok": cat_ok, "full_ok": full_ok,
            "got": f'{got["master_category"]} > {got["category"]} > {got["sub_category"]}',
            "expected": f'{exp["master"][0]} > {exp["category"][0]} > {exp["sub"][0]}',
            "confidence": r["confidence"], "sources": r.get("sources", []),
            "manual": bool(got.get("needs_manual_selection")), "error": bool(r.get("error")),
            "blocked": bool(r.get("blocked")), "seconds": round(dt, 1),
        }
        rows.append(row)
        mark = "OK " if full_ok else ("cat" if cat_ok else ("mst" if master_ok else "XX "))
        if args.verbose or not full_ok:
            print(f"#{case['id']:>2} {mark} {row['confidence']:6} {dt:4.1f}s | {row['got']}"
                  + ("" if full_ok else f"\n        expected: {row['expected']}"))

    n = len(rows)
    if not n:
        print("No cases run.")
        return 1
    summary = {
        "cases": n,
        "full_path_correct": f"{sum(r['full_ok'] for r in rows)}/{n}",
        "master_category_correct": f"{sum(r['master_ok'] for r in rows)}/{n}",
        "master_and_category_correct": f"{sum(r['category_ok'] for r in rows)}/{n}",
        "error_fallbacks": sum(r["error"] for r in rows),
        "manual_selection": sum(r["manual"] for r in rows),
        "blocked_by_guardrail": sum(r["blocked"] for r in rows),
        "confidence": {k: sum(r["confidence"] == k for r in rows) for k in ("high", "medium", "low")},
        "answers_with_sources": sum(bool(r["sources"]) for r in rows),
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 1),
    }
    print(json.dumps(summary, indent=2))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False),
                                   encoding="utf-8")
    return 0 if sum(r["full_ok"] for r in rows) == n else 1


if __name__ == "__main__":
    sys.exit(main())
