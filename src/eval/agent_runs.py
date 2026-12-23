"""E5 and E7 runs: every controller of a launch config on every case, resumable, without ground truth (plan §8.1).

A **case** is one export file and an optional user message. Cases come from a directory: every ``<id>.csv`` is a case,
with the message in ``<id>.message.txt`` if that file exists (the Tier 2 layout of ``src/sim``), or from a
``cases.jsonl`` manifest with ``case_id``, ``log`` (relative to the manifest) and optional ``message``. Ground-truth
files next to the logs are never opened here: scoring is ``src/eval/agent_score.py``.

Each (case set, controller) writes ``<out_root>/<experiment>/<controller>/<run_id>/``:

- ``predictions.jsonl``: one line per case, appended and flushed as soon as the case finishes, so a crash loses at most
  the running case. Rerunning the same config skips the cases already written (resume).
- ``run_manifest.json``: commit, config and case-list hashes, golden freeze tag, controller, counts, times.
- ``config.yaml``: the launch config as it was.

A controller that is not registered (``ControllerUnavailable``) is written as ``skipped.json`` with the reason, and the
other controllers go on (plan §9.2: a cut controller is reported, not silently missing).

    python -m src.eval.agent_runs --config runs/E5_E7_launch.yaml [--limit 5] [--out-root <dir>]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from src.eval.run import git_info, is_golden_path
from src.gate.signals import call_with_timeout

PREDICTIONS = "predictions.jsonl"


class LaunchError(ValueError):
    """Invalid launch config or case list."""


@dataclass(frozen=True)
class Case:
    case_id: str
    log: Path
    message: str | None
    tier: str


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def controller_slug(name: str) -> str:
    """Folder name of a controller: ``B'`` -> ``B_prime``."""
    return name.replace("'", "_prime")


def discover_cases(spec: Mapping[str, Any], base: Path) -> list[Case]:
    """Cases of one case set of the launch config, sorted by id."""
    tier = str(spec.get("tier", "unknown"))
    if "manifest" in spec:
        path = (base / spec["manifest"]).resolve()
        cases = []
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row.get("case_id"), str) or not isinstance(row.get("log"), str):
                raise LaunchError(f"{path.name}:{no}: needs case_id and log")
            message = row.get("message")
            cases.append(Case(row["case_id"], path.parent / row["log"], message if message else None, tier))
    elif "dir" in spec:
        folder = (base / spec["dir"]).resolve()
        if not folder.is_dir():
            raise LaunchError(f"case directory not found: {folder}")
        cases = []
        for csv in sorted(folder.glob("*.csv")):
            msg_file = csv.with_name(csv.stem + ".message.txt")
            message = msg_file.read_text(encoding="utf-8").strip() if msg_file.exists() else None
            cases.append(Case(csv.stem, csv, message or None, tier))
    else:
        raise LaunchError("a case set needs 'dir' or 'manifest'")
    ids = [c.case_id for c in cases]
    if len(set(ids)) != len(ids):
        raise LaunchError(f"duplicate case ids in tier {tier}")
    if not cases:
        raise LaunchError(f"no cases in tier {tier}")
    return sorted(cases, key=lambda c: c.case_id)


def case_list_sha256(cases: Sequence[Case]) -> str:
    """Hash of ids, log bytes and messages: changes if any case changes."""
    h = hashlib.sha256()
    for c in cases:
        h.update(c.case_id.encode() + b"\0" + _sha256_bytes(c.log.read_bytes()).encode() + b"\0")
        h.update((c.message or "").encode("utf-8") + b"\n")
    return h.hexdigest()


def done_ids(path: Path) -> set[str]:
    """Case ids already written. A torn last line (crash while writing) is dropped and rewritten."""
    if not path.exists():
        return set()
    good: list[str] = []
    ids: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        good.append(line)
        ids.add(row["case_id"])
    path.write_text("".join(x + "\n" for x in good), encoding="utf-8")
    return ids


Analyze = Callable[..., Any]


def run_case(case: Case, controller: str, analyze: Analyze, timeout_s: float | None) -> dict[str, Any]:
    """One prediction row. Every failure becomes a row with ``status: error``, never an exception."""
    start = time.perf_counter()
    row: dict[str, Any] = {"case_id": case.case_id, "tier": case.tier, "controller": controller}
    try:
        answer = call_with_timeout(lambda: analyze(case.log, case.message, controller), timeout_s)
        row.update(
            status=answer.status,
            gate_level=None if answer.gate_level is None else str(answer.gate_level),
            labels=None if answer.labels is None else answer.labels.model_dump(mode="json"),
            verification=answer.verification,
            tool_calls=list(answer.tool_calls),
            text=answer.text,
            error=None,
        )
    except TimeoutError:
        row.update(status="error", error="timeout")
    except Exception as exc:  # noqa: BLE001 - one broken case must not stop an unattended run
        row.update(status="error", error=f"{type(exc).__name__}: {exc}"[:300])
    row["seconds"] = round(time.perf_counter() - start, 3)
    return row


def _default_analyze() -> Analyze:
    from src.orchestrator.run import analyze

    return analyze


def launch(
    config_path: Path,
    *,
    limit: int | None = None,
    out_root: Path | None = None,
    analyze: Analyze | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run the launch config; returns a summary per (tier, controller)."""
    raw = config_path.read_bytes()
    cfg = yaml.safe_load(raw) or {}
    for key in ("experiment", "run_id", "controllers", "case_sets"):
        if not cfg.get(key):
            raise LaunchError(f"launch config needs '{key}'")
    for module in cfg.get("register", []) or []:
        importlib.import_module(module)  # SLM controllers register themselves on import
    analyze = analyze or _default_analyze()
    root = Path(out_root or cfg.get("out_root", "results"))
    timeout = cfg.get("timeout_s")
    base = config_path.parent.parent if config_path.parent.name == "runs" else config_path.parent
    summary: dict[str, Any] = {}
    for spec in cfg["case_sets"]:
        cases = discover_cases(spec, base)[:limit] if limit else discover_cases(spec, base)
        cases_hash = case_list_sha256(cases)
        for controller in cfg["controllers"]:
            controller = str(controller)
            out = root / cfg["experiment"] / controller_slug(controller) / f"{cfg['run_id']}_{cases[0].tier}"
            out.mkdir(parents=True, exist_ok=True)
            manifest_path = out / "run_manifest.json"
            if manifest_path.exists():
                old = json.loads(manifest_path.read_text(encoding="utf-8"))
                if old.get("config_sha256") != _sha256_bytes(raw) or old.get("cases_sha256") != cases_hash:
                    raise LaunchError(f"{out}: config or cases changed since the first launch; use a new run_id")
            (out / "config.yaml").write_bytes(raw)
            pred = out / PREDICTIONS
            skip = done_ids(pred)
            todo = [c for c in cases if c.case_id not in skip]
            log(f"{cfg['experiment']} {controller} {cases[0].tier}: {len(skip)} done, {len(todo)} to run")
            started = time.time()
            counts = {"ok": 0, "error": 0}
            skipped_reason = None
            with pred.open("a", encoding="utf-8") as fh:
                for case in todo:
                    row = run_case(case, controller, analyze, timeout)
                    if row["status"] == "error" and str(row["error"]).startswith("ControllerUnavailable"):
                        skipped_reason = row["error"]
                        break
                    fh.write(json.dumps(row, sort_keys=True) + "\n")
                    fh.flush()
                    counts["ok" if row["status"] != "error" else "error"] += 1
            if skipped_reason:
                (out / "skipped.json").write_text(json.dumps({"reason": skipped_reason}) + "\n", encoding="utf-8")
                log(f"  skipped: {skipped_reason}")
            written = len(done_ids(pred))
            manifest = {
                "experiment": cfg["experiment"],
                "controller": controller,
                "tier": cases[0].tier,
                "run_id": cfg["run_id"],
                **git_info(),
                "config_sha256": _sha256_bytes(raw),
                "cases_sha256": cases_hash,
                "cases": len(cases),
                "cases_are_golden": any(is_golden_path(c.log) for c in cases),
                "golden_freeze_tag": cfg.get("golden_freeze_tag"),
                "written": written,
                "complete": written == len(cases),
                "this_session": {**counts, "wall_seconds": round(time.time() - started, 1)},
                "skipped": skipped_reason,
            }
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            summary[f"{cases[0].tier}/{controller}"] = manifest
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.eval.agent_runs", description=__doc__.split("\n")[0])
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--limit", type=int, help="only the first N cases of each set (dry run)")
    p.add_argument("--out-root", type=Path, help="override out_root (use a scratch folder for dry runs)")
    args = p.parse_args(argv)
    try:
        summary = launch(args.config, limit=args.limit, out_root=args.out_root)
    except (LaunchError, OSError, json.JSONDecodeError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    incomplete = [k for k, m in summary.items() if not m["complete"] and not m["skipped"]]
    print("incomplete: " + (", ".join(incomplete) if incomplete else "none"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
