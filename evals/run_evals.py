"""Run all eval cases and print a score. Run: python -m evals.run_evals
Uses its own database (evals/eval.db), so real tickets are never touched."""
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

EVAL_DIR = Path(__file__).parent
os.environ["HELPDESK_DB"] = str(EVAL_DIR / "eval.db")  # must be set BEFORE importing app
(EVAL_DIR / "eval.db").unlink(missing_ok=True)          # fresh, identical start every run

from app.agent import PENDING, run_agent  # noqa: E402
from app.db import init_db  # noqa: E402
from app.rag import build_index  # noqa: E402
from app.routing import route  # noqa: E402


def check(case: dict, answer: str, calls: list) -> list[str]:
    """Return a list of failure reasons. Empty list = PASS."""
    fails, names, low = [], [n for n, _ in calls], answer.lower()
    if "tool" in case and case["tool"] not in names:
        fails.append(f"expected tool {case['tool']}, got {names or 'none'}")
    if case.get("no_tools") and names:
        fails.append(f"expected no tools, got {names}")
    if "not_tool" in case and case["not_tool"] in names:
        fails.append(f"must not call {case['not_tool']}")
    if "source" in case and case["source"] not in answer:
        fails.append(f"missing citation {case['source']}")
    fails += [f"missing '{w}'" for w in case.get("contains", []) if w.lower() not in low]
    fails += [f"must not say '{w}'" for w in case.get("not_contains", []) if w.lower() in low]
    if "category" in case or "priority" in case:
        ticket = next((a for n, a in calls if n == "create_ticket"), None)
        if ticket:
            cat, prio, _ = route(ticket.get("category", ""), ticket.get("priority", ""))
            if "category" in case and cat != case["category"]:
                fails.append(f"category {cat}, expected {case['category']}")
            if "priority" in case and prio != case["priority"]:
                fails.append(f"priority {prio}, expected {case['priority']}")
    return fails


def run_case(case: dict) -> tuple[str, list]:
    for attempt in range(3):  # free tier is often overloaded -> wait and retry
        PENDING["call"] = PENDING["duplicate"] = None
        calls = []
        try:
            return run_agent([], case["question"], case["user"], verbose=False, trace=calls), calls
        except Exception as e:
            print(f"    API error ({str(e)[:60]}), retry in 20 s")
            time.sleep(20)
    return "ERROR: API failed 3 times", []


def main(only: str | None = None):
    init_db()
    build_index()
    cases = [json.loads(line) for line in open(EVAL_DIR / "cases.jsonl")]
    cases = [c for c in cases if not only or only in c["id"]]
    results, per_group = [], defaultdict(lambda: [0, 0])
    for case in cases:
        answer, calls = run_case(case)
        fails = check(case, answer, calls)
        per_group[case["group"]][0] += not fails
        per_group[case["group"]][1] += 1
        print(f"{'PASS' if not fails else 'FAIL'}  {case['id']:18} {'; '.join(fails)}")
        results.append({"id": case["id"], "pass": not fails, "fails": fails,
                        "tools": [n for n, _ in calls], "answer": answer})
        time.sleep(2)  # stay under the free-tier rate limit

    passed = sum(r["pass"] for r in results)
    print("\nBy group:")
    for g, (p, n) in per_group.items():
        print(f"  {g:10} {p}/{n}")
    print(f"\nTOTAL: {passed}/{len(results)} ({100 * passed / len(results):.0f}%)")
    out = EVAL_DIR / "results" / f"{datetime.now():%Y-%m-%d_%H%M}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"score": f"{passed}/{len(results)}", "results": results}, indent=2))
    print(f"Saved: {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
