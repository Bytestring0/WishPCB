"""Run the published text-only benchmark against one explicitly selected model."""
import argparse
import json
import os
from pathlib import Path

from . import jobs
from .journal import write_json

CASES = [
    ("请将 MID 整网线宽改到 16mil", "planned", {"net":"MID","width":"16mil"}),
    ("把 SENSE_IN 整网加宽至 0.3mm", "planned", {"net":"SENSE_IN","width":"0.3mm"}),
    ("把 MID 整网加宽", "waiting_input", {"net":"MID"}),
    ("请换封装", "unsupported", None),
    ("将图元 ID e9b7779281805de9 这一段改到 16mil", "planned",
     {"segment":"e9b7779281805de9","width":"16mil"}),
]


def evaluate(root):
    source = Path(__file__).resolve().parents[1] / "docs/evidence/segment/before.json"
    root.mkdir(parents=True, exist_ok=False)
    results = []
    for i, (wish, state, proposal) in enumerate(CASES):
        row = jobs.start(root / str(i), source, wish=wish)
        actual = {k: row[k] for k in ("state", "proposal", "provider", "question", "error") if k in row}
        passed = row["state"] == state and row.get("proposal") == proposal
        results.append(dict(wish=wish, expected_state=state, expected_proposal=proposal,
                            actual=actual, passed=passed))
    report = dict(provider=os.getenv("WISH_PROVIDER", "compatible"), model=os.environ["WISH_MODEL"],
                  passed=sum(r["passed"] for r in results), total=len(results), checks=results)
    write_json(root / "checks.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not os.getenv("WISH_MODEL"):
        parser.error("请先配置 WISH_MODEL 和提供商")
    result = evaluate(args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["passed"] == result["total"] else 1)
