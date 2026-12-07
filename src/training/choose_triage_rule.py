"""Choose and report the triage decision rule of a trained classifier run (issue D14, classifier-design.md §3).

Reads ``dev_predictions.jsonl`` of a run (triage_dev + red_dev only, never golden), picks ``tau_red`` for red recall
>= the target, then the lowest green false-positive rate, and writes ``decision.json`` next to it. Copy the printed
``decision`` block into the classifier config to freeze it before any golden run.

    python -m src.training.choose_triage_rule results/E4/classifier/<run_id> [--target 0.95]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from src.training.triage_decision import DecisionRule, choose_rule, decide
from src.training.triage_metrics import triage_metrics


def read_predictions(run_dir: Path) -> list[dict[str, Any]]:
    """Rows ``{item_id, source, label, probs}``; refuses a run directory under ``golden``."""
    path = run_dir / "dev_predictions.jsonl"
    if "golden" in {p.lower() for p in path.resolve().parts}:
        raise ValueError("the decision rule is never chosen on golden data")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows or any(r["source"] not in ("triage_dev", "red_dev") for r in rows):
        raise ValueError(f"{path}: expected triage_dev and red_dev rows only")
    return rows


def report(rows: list[dict[str, Any]], target: float) -> dict[str, Any]:
    """The chosen rule on all rows, and the argmax and chosen metrics on triage_dev alone (its class mix is natural)."""
    chosen = choose_rule([r["probs"] for r in rows], [r["label"] for r in rows], target)
    rule = DecisionRule(**chosen["rule"])
    triage_dev = [r for r in rows if r["source"] == "triage_dev"]

    def on_triage_dev(r: DecisionRule) -> dict[str, Any]:
        return triage_metrics([x["label"] for x in triage_dev], [decide(x["probs"], r) for x in triage_dev])

    return {
        **chosen,
        "n": {"triage_dev": len(triage_dev), "red_dev": len(rows) - len(triage_dev)},
        "triage_dev_argmax": on_triage_dev(DecisionRule()),
        "triage_dev_chosen": on_triage_dev(rule),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--target", type=float, default=0.95, help="red recall target on triage_dev + red_dev")
    args = parser.parse_args(argv)
    result = report(read_predictions(args.run_dir), args.target)
    (args.run_dir / "decision.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    m = result["metrics"]
    print(yaml.safe_dump({"decision": result["rule"]}, sort_keys=False).rstrip())
    lo, hi = m["red_recall_wilson95"]
    print(f"red recall {m['red_recall']:.3f} (Wilson 95% {lo:.3f}-{hi:.3f}), green FPR {m['green_fpr']:.3f}, "
          f"macro F1 {m['macro_f1']:.3f}, target reached: {result['target_reached']}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
