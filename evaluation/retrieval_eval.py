"""
evaluation/retrieval_eval.py — retrieval & confidence regression check.

Runs the same retrieve → rerank → assess_confidence path the RMS preflight uses
over evaluation/retrieval_test.json and reports:
  * hit@1 / hit@3 / MRR — is the expected document retrieved?
  * reranker score distributions for in-KB vs out-of-KB questions
  * confidence labels with the current thresholds (out-of-KB must not be "high")
  * chunk token sizes vs the embedder / reranker windows

No Gemini calls. Usage:
    python -m evaluation.retrieval_eval            # summary
    python -m evaluation.retrieval_eval --verbose  # per-question rows
    python -m evaluation.retrieval_eval --json out.json
"""

import argparse
import json
import logging
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.WARNING)

import config  # noqa: E402
from rag.retriever import retrieve  # noqa: E402
from rag.reranker import rerank, assess_confidence  # noqa: E402

_TEST_FILE = Path(__file__).with_name("retrieval_test.json")


def _norm(text: str) -> str:
    """Strip markdown/table markup so answer phrases match across table cells."""
    text = re.sub(r"<br>|<[^>]+>|[*|#_]", " ", text or "")
    return re.sub(r"\s+", " ", text).lower()


def _run_one(q: str) -> dict:
    raw = retrieve(q, top_k=config.TOP_K_RETRIEVAL)
    ranked = rerank(q, raw, top_k=config.TOP_K_RERANK) if raw else []
    return {
        "files": [c.get("file_name") or c.get("doc_name") or "" for c in ranked],
        "context": _norm(" ".join(c.get("text", "") for c in ranked)),
        "top": ranked[0].get("rerank_score_norm", 0.0) if ranked else 0.0,
        "confidence": assess_confidence(ranked),
    }


def _chunk_token_stats() -> dict:
    from ingestion.embedder import get_collection, get_embed_model
    tok = get_embed_model().tokenizer
    docs = get_collection().get(include=["documents"])["documents"]
    lens = [len(tok(d, add_special_tokens=True)["input_ids"]) for d in docs]
    if not lens:
        return {"chunks": 0}
    return {
        "chunks": len(lens),
        "max": max(lens),
        "mean": round(statistics.mean(lens)),
        "over_embedder_256": sum(l > 256 for l in lens),
        "over_reranker_512": sum(l > 512 for l in lens),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", type=str, default="")
    args = ap.parse_args()

    data = json.loads(_TEST_FILE.read_text(encoding="utf-8"))
    rows_in, rows_out = [], []

    for item in data["in_kb"]:
        r = _run_one(item["q"])
        want = item["expected_file"].lower()
        rank = next((i + 1 for i, f in enumerate(r["files"]) if want in f.lower()), None)
        phrase = item.get("expected_text")
        answer_hit = None if not phrase else _norm(phrase) in r.pop("context")
        r.pop("context", None)
        r.update(q=item["q"], expected=item["expected_file"], rank=rank, answer_in_context=answer_hit)
        rows_in.append(r)
        if args.verbose:
            ans = {True: "ans+", False: "ans-", None: "    "}[answer_hit]
            print(f"{'OK ' if rank == 1 else ('@%d' % rank if rank else 'MISS')} {ans} {r['top']:.2f} {r['confidence']:6} | {item['q'][:70]}"
                  + ("" if rank == 1 else f"  -> got {r['files'][:1]}"))

    for q in data["out_of_kb"]:
        r = _run_one(q)
        r.pop("context", None)
        r.update(q=q)
        rows_out.append(r)
        if args.verbose:
            print(f"OUT {r['top']:.2f} {r['confidence']:6} | {q[:70]}  -> {r['files'][:1]}")

    n = len(rows_in)
    hit1 = sum(r["rank"] == 1 for r in rows_in)
    hit3 = sum(r["rank"] is not None and r["rank"] <= 3 for r in rows_in)
    with_phrase = [r for r in rows_in if r["answer_in_context"] is not None]
    answer_hits = sum(bool(r["answer_in_context"]) for r in with_phrase)
    mrr = sum(1 / r["rank"] for r in rows_in if r["rank"]) / n
    s_in = sorted(r["top"] for r in rows_in)
    s_out = sorted(r["top"] for r in rows_out)

    def conf_counts(rows):
        return {k: sum(r["confidence"] == k for r in rows) for k in ("high", "medium", "low")}

    summary = {
        "thresholds": {"high": config.RERANK_HIGH_THRESHOLD, "medium": config.RERANK_MEDIUM_THRESHOLD,
                       "gap": config.RERANK_GAP_THRESHOLD},
        "top_k": {"retrieval": config.TOP_K_RETRIEVAL, "rerank": config.TOP_K_RERANK},
        "chunks": _chunk_token_stats(),
        "in_kb": {"n": n, "hit@1": hit1, "hit@3": hit3, "mrr": round(mrr, 3),
                  "answer_in_context": f"{answer_hits}/{len(with_phrase)}",
                  "top_score_min": round(s_in[0], 3), "top_score_median": round(s_in[n // 2], 3),
                  "confidence": conf_counts(rows_in)},
        "out_of_kb": {"n": len(rows_out), "top_score_median": round(s_out[len(s_out) // 2], 3),
                      "top_score_max": round(s_out[-1], 3), "confidence": conf_counts(rows_out)},
    }
    print(json.dumps(summary, indent=2))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "in_kb": rows_in, "out_of_kb": rows_out},
                                              indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
