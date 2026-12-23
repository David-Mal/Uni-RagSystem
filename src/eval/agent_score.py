"""Score E5/E7 predictions against Tier 1 / Tier 2 ground truth (plan §7). Reads files only.

Predictions: ``predictions.jsonl`` of ``src/eval/agent_runs.py`` (one controller, one tier). Ground truth: a directory
with ``<case_id>.ground-truth.json`` (``src/sim`` format: ``gate_outcome``, ``analysis`` = ``{hypotheses,
abstention}`` or null for red/unreadable, ``cluster_id``, ``has_confounder``, ``has_numeric_trap``).

Metrics (each with a cluster bootstrap 95 % CI over ``cluster_id`` where it is a rate or F1):

- **Hypotheses.** An assertion is the key ``(hypothesis_label, exercise_id, muscle)``. ``lenient`` matches the key,
  ``strict`` the key and ``evidence_level``. Micro precision, recall and F1 over all cases (a case with no analysis
  expects no assertion), and per label. A prediction that is an error, red or a clarification asserts nothing.
- **Abstention.** On cases whose truth has an analysis: positive = ``full`` or ``partial``. Precision and recall of
  the positive class, and exact accuracy of the level (full / partial / none). No predicted analysis counts as
  ``full`` (the system answered nothing).
- **Gate outcome accuracy.** Predicted outcome: ``unreadable``, ``red``, else the gate level; ``error`` for a failed
  case. Plus a confusion matrix.
- **Run health.** Error rate, timeout rate, mean tool calls; with ``--ref`` (controller A's predictions), the share of
  cases with the same tool set as A (the tool-call correctness of E5, with A as the deterministic reference).
- **Subsets.** The hypothesis block again on ``has_confounder`` and ``has_numeric_trap`` cases.

    python -m src.eval.agent_score --pred <run>/predictions.jsonl --truth <dir> --out <eval dir> [--ref <A preds>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from src.eval.run import git_info, is_golden_path
from src.eval.stats import bootstrap, group_sum

Key = tuple[str, str | None, str | None]
OUTCOMES = ("green", "yellow", "red", "unreadable", "error")


class ScoreError(ValueError):
    pass


def _f1(tp: float, fp: float, fn: float) -> dict[str, float | None]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    # 2tp / (2tp + fp + fn): equal to 2PR / (P + R) and defined whenever anything was expected or predicted.
    f = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    return {"precision": p, "recall": r, "f1": f}


def _keys(hypotheses: Sequence[Mapping[str, Any]] | None, strict: bool) -> set[tuple[Any, ...]]:
    out: set[tuple[Any, ...]] = set()
    for h in hypotheses or []:
        key: tuple[Any, ...] = (h["hypothesis_label"], h.get("exercise_id"), h.get("muscle"))
        out.add((*key, h["evidence_level"]) if strict else key)
    return out


def predicted_outcome(row: Mapping[str, Any]) -> str:
    if row["status"] == "error":
        return "error"
    if row["status"] in ("unreadable", "red"):
        return str(row["status"])
    return str(row.get("gate_level") or "error")


def _pred_hypotheses(row: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    labels = row.get("labels") if row.get("status") == "analysis" else None
    return list((labels or {}).get("hypotheses", []))


def _pred_abstain(row: Mapping[str, Any]) -> str:
    labels = row.get("labels") if row.get("status") == "analysis" else None
    return str(labels["abstention"]["abstain"]) if labels else "full"


def case_vector(row: Mapping[str, Any], truth: Mapping[str, Any], ref: Mapping[str, Any] | None) -> list[float]:
    """Additive counts of one case, in the order of ``COLUMNS``."""
    analysis = truth.get("analysis")
    gold_h = analysis["hypotheses"] if analysis else []
    vec: list[float] = []
    for strict in (False, True):
        g, p = _keys(gold_h, strict), _keys(_pred_hypotheses(row), strict)
        vec += [len(g & p), len(p - g), len(g - p)]
    if analysis:
        gold_pos = analysis["abstention"]["abstain"] != "none"
        pred_level = _pred_abstain(row)
        pred_pos = pred_level != "none"
        vec += [1, float(gold_pos and pred_pos), float(pred_pos and not gold_pos), float(gold_pos and not pred_pos),
                float(pred_level == analysis["abstention"]["abstain"])]  # fmt: skip
    else:
        vec += [0, 0, 0, 0, 0]
    vec += [float(predicted_outcome(row) == truth["gate_outcome"]), float(row["status"] == "error"),
            float(row.get("error") == "timeout"), float(len(row.get("tool_calls") or []))]  # fmt: skip
    if ref is not None:
        vec += [1, float(set(row.get("tool_calls") or []) == set(ref.get("tool_calls") or []))]
    else:
        vec += [0, 0]
    return vec


COLUMNS = ("l_tp", "l_fp", "l_fn", "s_tp", "s_fp", "s_fn", "abst_n", "abst_tp", "abst_fp", "abst_fn", "abst_exact",
           "gate_ok", "error", "timeout", "tool_calls", "ref_n", "ref_same")  # fmt: skip


def statistic(sums: Sequence[float], n: int) -> dict[str, float | None]:
    s = dict(zip(COLUMNS, sums, strict=True))
    lenient, strict = _f1(s["l_tp"], s["l_fp"], s["l_fn"]), _f1(s["s_tp"], s["s_fp"], s["s_fn"])
    abst = _f1(s["abst_tp"], s["abst_fp"], s["abst_fn"])
    return {
        "hyp_lenient_f1": lenient["f1"], "hyp_lenient_precision": lenient["precision"],
        "hyp_lenient_recall": lenient["recall"], "hyp_strict_f1": strict["f1"],
        "abstention_precision": abst["precision"], "abstention_recall": abst["recall"],
        "abstention_exact": s["abst_exact"] / s["abst_n"] if s["abst_n"] else None,
        "gate_accuracy": s["gate_ok"] / n if n else None,
        "error_rate": s["error"] / n if n else None, "timeout_rate": s["timeout"] / n if n else None,
        "mean_tool_calls": s["tool_calls"] / n if n else None,
        "tool_set_same_as_ref": s["ref_same"] / s["ref_n"] if s["ref_n"] else None,
    }  # fmt: skip


def block(rows: Sequence[Mapping[str, Any]], truths: Mapping[str, Mapping[str, Any]],
          refs: Mapping[str, Mapping[str, Any]] | None, resamples: int, seed: int) -> dict[str, Any]:  # fmt: skip
    if not rows:
        return {"cases": 0}
    vectors = [case_vector(r, truths[r["case_id"]], refs.get(r["case_id"]) if refs else None) for r in rows]
    clusters = [str(truths[r["case_id"]].get("cluster_id", r["case_id"])) for r in rows]
    n = len(rows)
    point = statistic([sum(c) for c in zip(*vectors, strict=True)], n)
    # A trailing 1 per case: summed per cluster it is the cluster size, so rates over n follow each resample.
    units = group_sum([[*v, 1.0] for v in vectors], clusters)
    ci = bootstrap(units, lambda s: statistic(s[:-1], int(s[-1])), resamples, seed)
    return {"cases": n, "clusters": len(set(clusters)), "point": point,
            "ci95": {k: v for k, v in ci.items() if k in ("hyp_lenient_f1", "hyp_strict_f1", "abstention_precision",
                     "abstention_recall", "gate_accuracy")}}  # fmt: skip


def per_label(rows: Sequence[Mapping[str, Any]], truths: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    counts: dict[str, list[int]] = {}
    for r in rows:
        analysis = truths[r["case_id"]].get("analysis")
        g, p = _keys(analysis["hypotheses"] if analysis else [], False), _keys(_pred_hypotheses(r), False)
        for key in g | p:
            c = counts.setdefault(str(key[0]), [0, 0, 0])
            c[0 if key in g and key in p else 1 if key in p else 2] += 1
    return {label: {"tp": c[0], "fp": c[1], "fn": c[2], **_f1(*c)} for label, c in sorted(counts.items())}


def confusion(rows: Sequence[Mapping[str, Any]], truths: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    m = {g: dict.fromkeys(OUTCOMES, 0) for g in OUTCOMES[:4]}
    for r in rows:
        m[truths[r["case_id"]]["gate_outcome"]][predicted_outcome(r)] += 1
    return m


def score(rows: Sequence[Mapping[str, Any]], truths: Mapping[str, Mapping[str, Any]],
          refs: Mapping[str, Mapping[str, Any]] | None = None, resamples: int = 2000, seed: int = 0) -> dict[str, Any]:  # fmt: skip
    missing = sorted({r["case_id"] for r in rows} - set(truths))
    if missing:
        raise ScoreError(f"{len(missing)} predicted cases have no ground truth")
    subsets = {name: [r for r in rows if truths[r["case_id"]].get(name)] for name in ("has_confounder",
               "has_numeric_trap")}  # fmt: skip
    return {
        "all": block(rows, truths, refs, resamples, seed),
        "per_label": per_label(rows, truths),
        "gate_confusion": confusion(rows, truths),
        "subsets": {k: block(v, truths, None, resamples, seed) for k, v in subsets.items()},
        "missing_predictions": len(set(truths) - {r["case_id"] for r in rows}),
    }


def _read_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def read_truths(folder: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f in sorted(folder.glob("*.ground-truth.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        if "gate_outcome" not in data:
            raise ScoreError(f"{f.name}: no gate_outcome")
        out[f.name.removesuffix(".ground-truth.json")] = data
    if not out:
        raise ScoreError(f"no *.ground-truth.json in {folder}")
    return out


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.eval.agent_score", description=__doc__.split("\n")[0])
    p.add_argument("--pred", type=Path, required=True)
    p.add_argument("--truth", type=Path, required=True, help="folder with <case_id>.ground-truth.json")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--ref", type=Path, help="controller A predictions, for tool-set agreement")
    p.add_argument("--resamples", type=int, default=2000)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)
    try:
        rows = _read_rows(args.pred)
        refs = {r["case_id"]: r for r in _read_rows(args.ref)} if args.ref else None
        metrics = score(rows, read_truths(args.truth), refs, args.resamples, args.seed)
        if (args.out / "metrics.json").exists():
            raise ScoreError(f"{args.out / 'metrics.json'} exists; use a new folder")
    except (ScoreError, OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {**git_info(), "pred_sha256": hashlib.sha256(args.pred.read_bytes()).hexdigest(),
                "truth_dir": str(args.truth), "truth_is_golden": is_golden_path(args.truth),
                "resamples": args.resamples, "seed": args.seed}  # fmt: skip
    (args.out / "run_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    pt = metrics["all"]["point"]
    print(f"cases {metrics['all']['cases']}  hyp F1 lenient {pt['hyp_lenient_f1']}  strict {pt['hyp_strict_f1']}  "
          f"gate acc {pt['gate_accuracy']}  errors {pt['error_rate']}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
