"""
evaluation/guardrail_eval.py — academic-integrity filter regression check.

Runs rag.context_builder.check_guardrails over evaluation/guardrail_test.json.
No Gemini calls; exits with status 1 if any case is wrong.

    python -m evaluation.guardrail_eval
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.context_builder import check_guardrails  # noqa: E402

_TEST_FILE = Path(__file__).with_name("guardrail_test.json")


def main() -> int:
    data = json.loads(_TEST_FILE.read_text(encoding="utf-8"))
    missed = [q for q in data["should_block"] if not check_guardrails(q)]
    false_pos = [(q, check_guardrails(q)) for q in data["should_allow"] if check_guardrails(q)]

    nb, na = len(data["should_block"]), len(data["should_allow"])
    print(f"Blocked correctly : {nb - len(missed)}/{nb}")
    print(f"Allowed correctly : {na - len(false_pos)}/{na}")
    for q in missed:
        print(f"  MISSED (not blocked): {q}")
    for q, why in false_pos:
        print(f"  FALSE POSITIVE (blocked): {q}  ->  {why[:70]}...")
    return 1 if (missed or false_pos) else 0


if __name__ == "__main__":
    sys.exit(main())
