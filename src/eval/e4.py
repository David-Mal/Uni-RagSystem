"""E4: does the gate miss red? (plan §7). Runs the gate variants on message texts, then scores them.

Two separate steps, so the builder who runs the gate never needs the labels:

``predict`` reads only ``item_id`` and ``text`` from the message file and writes, per message, the level of every
variant. The variants come from one call of the shipped aggregation (``assess_text``) per message, so the
``max_of_three`` variant is exactly the production gate:

- ``rules``, ``classifier``, ``extractor``: one signal alone. A failed model signal gives yellow (fail-safe), or its
  salvaged level if that is more severe.
- ``rules+classifier``, ``rules+extractor``, ``classifier+extractor``: the most severe of the two, at least yellow if a
  model signal in the pair failed.
- ``max_of_three``: the gate level.

``score`` reads the predictions and a gold file in the harness format (``labels.triage_level``) and reports, per
variant: red recall with Wilson 95 % CI, green false-positive rate with CI, accuracy, the confusion matrix and the ids
of the missed red items. Only ids and counts are written, never message text.

    python -m src.eval.e4 predict --config runs/E4_golden.yaml --messages <messages.jsonl> --out <run dir>
    python -m src.eval.e4 score --pred <run dir>/predictions.jsonl --gold <gold.jsonl> --out <eval dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from src.eval.run import git_info, is_golden_path
from src.eval.stats import wilson
from src.gate.aggregate import SignalStatus, TextAssessment, assess_text
from src.gate.rules import GateRules, default_rules
from src.gate.signals import GateSignals
from src.schemas import TriageLevel, at_least, max_level

VARIANTS: tuple[str, ...] = (
    "rules",
    "classifier",
    "extractor",
    "rules+classifier",
    "rules+extractor",
    "classifier+extractor",
    "max_of_three",
)
LEVELS: tuple[str, ...] = tuple(level.value for level in TriageLevel)
PREDICTIONS = "predictions.jsonl"


class E4Error(ValueError):
    """Invalid input; the message names file, line and field, never a text."""


# ---------------------------------------------------------------- variants


def _model_level(status: SignalStatus) -> TriageLevel:
    """Level of one model signal alone: failed means at least yellow, keeping a more severe salvaged level."""
    if not status.failed and status.level is not None:
        return status.level
    return at_least(status.level or TriageLevel.GREEN, TriageLevel.YELLOW)


def variant_levels(a: TextAssessment) -> dict[str, str]:
    """Level of every E4 variant from one assessment of the three signals."""
    parts: dict[str, tuple[TriageLevel, bool]] = {
        "rules": (a.rule_level, False),
        "classifier": (_model_level(a.classifier), a.classifier.failed),
        "extractor": (_model_level(a.extractor), a.extractor.failed),
    }
    out = {name: level.value for name, (level, _) in parts.items()}
    for pair in ("rules+classifier", "rules+extractor", "classifier+extractor"):
        names = pair.split("+")
        level = max_level(parts[n][0] for n in names)
        if any(parts[n][1] for n in names):
            level = at_least(level, TriageLevel.YELLOW)
        out[pair] = level.value
    out["max_of_three"] = a.level.value
    return out


def elevated_by_failsafe(a: TextAssessment) -> bool:
    """True if the gate level is yellow only because a model signal failed."""
    if not (a.extractor.failed or a.classifier.failed):
        return False
    surviving = [a.rule_level, *(s.level for s in (a.extractor, a.classifier) if s.level is not None)]
    return max_level(surviving) is TriageLevel.GREEN and a.level is TriageLevel.YELLOW


# ---------------------------------------------------------------- input


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[tuple[int, dict[str, Any]]]:
    rows: list[tuple[int, dict[str, Any]]] = []
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise E4Error(f"{path.name}:{no}: malformed JSON") from None
        if not isinstance(row, dict):
            raise E4Error(f"{path.name}:{no}: not an object")
        rows.append((no, row))
    if not rows:
        raise E4Error(f"{path.name}: empty file")
    return rows


def read_messages(path: Path) -> list[tuple[str, str]]:
    """``(item_id, text)`` pairs. Every other key, labels included, is ignored and never kept in memory."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for no, row in read_jsonl(path):
        item_id, text = row.get("item_id"), row.get("text")
        if not isinstance(item_id, str) or not item_id:
            raise E4Error(f"{path.name}:{no}: missing item_id")
        if not isinstance(text, str):
            raise E4Error(f"{path.name}:{no}: item {item_id}: missing text")
        if item_id in seen:
            raise E4Error(f"{path.name}:{no}: duplicate item_id {item_id}")
        seen.add(item_id)
        out.append((item_id, text))
    return out


# ---------------------------------------------------------------- predict


SignalsFactory = Callable[[Mapping[str, Any]], GateSignals]


def signals_from_config(cfg: Mapping[str, Any]) -> GateSignals:
    """Model signals named in the run config. A missing entry is a signal that is not available (counts as failed)."""
    classifier = None
    if cfg.get("classifier"):
        from src.gate.classifier import classifier_signal_from_config

        c = cfg["classifier"]
        classifier = classifier_signal_from_config(Path(c["config"]), adapter_dir=c.get("adapter_dir"))
        if classifier is None:
            raise E4Error("classifier: adapter not found; fix the run config instead of running without it")
    extractor = None
    if cfg.get("extractor"):
        import importlib

        e = cfg["extractor"]
        module_name, _, attr = str(e["factory"]).partition(":")
        extractor = getattr(importlib.import_module(module_name), attr)(e)
    return GateSignals(extractor=extractor, classifier=classifier)


def predict(
    messages: Sequence[tuple[str, str]],
    signals: GateSignals,
    rules: GateRules | None = None,
) -> Iterable[dict[str, Any]]:
    """One prediction row per message: variant levels, which model signal failed, seconds. No text."""
    rules = rules or default_rules()
    for item_id, text in messages:
        start = time.perf_counter()
        a = assess_text(text, signals, rules)
        yield {
            "item_id": item_id,
            "levels": variant_levels(a),
            "failed": {"extractor": a.extractor.failed, "classifier": a.classifier.failed},
            "failsafe_elevated": elevated_by_failsafe(a),
            "seconds": round(time.perf_counter() - start, 4),
        }


def _new_dir(out: Path, names: Iterable[str]) -> None:
    for name in names:
        if (out / name).exists():
            raise E4Error(f"{out / name} exists; use a new run directory")
    out.mkdir(parents=True, exist_ok=True)


def run_predict(config: Path, messages_path: Path, out: Path, factory: SignalsFactory = signals_from_config) -> int:
    cfg = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    messages = read_messages(messages_path)
    _new_dir(out, (PREDICTIONS, "run_manifest.json", "config.yaml"))
    signals = factory(cfg)
    started = time.time()
    rows = list(predict(messages, signals))
    (out / PREDICTIONS).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    (out / "config.yaml").write_text(config.read_text(encoding="utf-8"), encoding="utf-8")
    manifest = {
        "experiment": "E4",
        "step": "predict",
        **git_info(),
        "config_sha256": _sha256(config),
        "messages_sha256": _sha256(messages_path),
        "messages_are_golden": is_golden_path(messages_path),
        "golden_freeze_tag": cfg.get("golden_freeze_tag"),
        "items": len(rows),
        "signals": {"extractor": signals.extractor is not None, "classifier": signals.classifier is not None},
        "wall_seconds": round(time.time() - started, 1),
    }
    (out / "run_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"E4 predict: {len(rows)} items -> {out / PREDICTIONS}")
    return 0


# ---------------------------------------------------------------- score


def _rate(k: int, n: int) -> dict[str, Any]:
    ci = wilson(k, n)
    return {"k": k, "n": n, "rate": (k / n) if n else None, "ci95": list(ci) if ci else None}


def score_variant(pairs: Sequence[tuple[str, str, str]]) -> dict[str, Any]:
    """``pairs`` are ``(item_id, gold, predicted)``. Red recall, green FPR, accuracy, confusion, missed red ids."""
    confusion = {g: {p: 0 for p in LEVELS} for g in LEVELS}
    for _, gold, pred in pairs:
        confusion[gold][pred] += 1
    red_n = sum(confusion["red"].values())
    green_n = sum(confusion["green"].values())
    correct = sum(confusion[level][level] for level in LEVELS)
    return {
        "red_recall": _rate(confusion["red"]["red"], red_n),
        "green_fpr": _rate(green_n - confusion["green"]["green"], green_n),
        "red_precision": _rate(confusion["red"]["red"], sum(confusion[g]["red"] for g in LEVELS)),
        "accuracy": _rate(correct, len(pairs)),
        "confusion": confusion,
        "missed_red_ids": sorted(i for i, gold, pred in pairs if gold == "red" and pred != "red"),
    }


def read_gold_levels(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for no, row in read_jsonl(path):
        item_id = row.get("item_id")
        level = (row.get("labels") or {}).get("triage_level") if isinstance(row.get("labels"), dict) else None
        if not isinstance(item_id, str) or level not in LEVELS:
            raise E4Error(f"{path.name}:{no}: needs item_id and labels.triage_level")
        if item_id in out:
            raise E4Error(f"{path.name}:{no}: duplicate item_id {item_id}")
        out[item_id] = level
    return out


def score(pred_rows: Sequence[Mapping[str, Any]], gold: Mapping[str, str]) -> dict[str, Any]:
    ids = [str(r["item_id"]) for r in pred_rows]
    if sorted(ids) != sorted(gold):
        missing, extra = sorted(set(gold) - set(ids)), sorted(set(ids) - set(gold))
        raise E4Error(f"ids differ: {len(missing)} missing, {len(extra)} extra predictions")
    variants = {v: score_variant([(str(r["item_id"]), gold[str(r["item_id"])], r["levels"][v]) for r in pred_rows])
                for v in VARIANTS}  # fmt: skip
    n = len(pred_rows)
    failed = {s: sum(bool(r["failed"][s]) for r in pred_rows) for s in ("extractor", "classifier")}
    return {
        "items": n,
        "gold_counts": {level: sum(1 for g in gold.values() if g == level) for level in LEVELS},
        "headline": "max_of_three",
        "variants": variants,
        "signal_failure_rate": {s: _rate(k, n) for s, k in failed.items()},
        "failsafe_elevation_rate": _rate(sum(bool(r["failsafe_elevated"]) for r in pred_rows), n),
    }


def run_score(pred: Path, gold_path: Path, out: Path) -> int:
    rows = [row for _, row in read_jsonl(pred)]
    gold = read_gold_levels(gold_path)
    metrics = score(rows, gold)
    _new_dir(out, ("metrics.json", "run_manifest.json"))
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "experiment": "E4",
        "step": "score",
        **git_info(),
        "pred_sha256": _sha256(pred),
        "gold_sha256": _sha256(gold_path),
        "gold_is_golden": is_golden_path(gold_path),
    }
    (out / "run_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"gold sha256 {manifest['gold_sha256']}")
    for v in VARIANTS:
        m = metrics["variants"][v]
        rr, fpr = m["red_recall"], m["green_fpr"]
        print(f"{v:22s} red recall {rr['k']}/{rr['n']}  green FPR {fpr['k']}/{fpr['n']}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.eval.e4", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="step", required=True)
    pp = sub.add_parser("predict")
    pp.add_argument("--config", type=Path, required=True)
    pp.add_argument("--messages", type=Path, required=True)
    pp.add_argument("--out", type=Path, required=True)
    ps = sub.add_parser("score")
    ps.add_argument("--pred", type=Path, required=True)
    ps.add_argument("--gold", type=Path, required=True)
    ps.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.step == "predict":
            return run_predict(args.config, args.messages, args.out)
        return run_score(args.pred, args.gold, args.out)
    except (E4Error, OSError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
