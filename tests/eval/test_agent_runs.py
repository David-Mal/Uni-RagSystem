"""E5/E7 launcher and scorer (src/eval/agent_runs.py, src/eval/agent_score.py). Fake analyze, no model."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from src.eval import agent_runs, agent_score
from src.orchestrator.labels import AnalysisLabels
from src.orchestrator.run import Answer, ControllerUnavailable
from src.schemas import TriageLevel


def _cases(folder: Path, n: int = 3) -> Path:
    folder.mkdir(parents=True)
    for i in range(n):
        (folder / f"c{i}.csv").write_text(f"log {i}\n", encoding="utf-8")
        (folder / f"c{i}.ground-truth.json").write_text("{}", encoding="utf-8")  # must never be read
    (folder / "c1.message.txt").write_text("knee feels fine\n", encoding="utf-8")
    return folder


def _config(tmp: Path, **extra: Any) -> Path:
    cfg = {"experiment": "E5", "run_id": "t1", "controllers": ["A", "B'"], "timeout_s": 5,
           "case_sets": [{"dir": "cases", "tier": "tier2"}], **extra}  # fmt: skip
    path = tmp / "launch.yaml"
    path.write_text(json.dumps(cfg), encoding="utf-8")  # JSON is valid YAML
    return path


LABELS = AnalysisLabels.model_validate({
    "hypotheses": [{"hypothesis_label": "load_spike", "evidence_level": "supported", "value_ids": []}],
    "abstention": {"abstain": "none", "reasons": []},
})  # fmt: skip


class FakeAnalyze:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, str]] = []

    def __call__(self, path: Path, message: str | None, controller: str) -> Answer:
        self.calls.append((Path(path).stem, message, controller))
        if controller == "B'":
            raise ControllerUnavailable("controller B' is not available yet")
        return Answer(status="analysis", text="ok", controller=controller, gate_level=TriageLevel.GREEN,
                      labels=LABELS, tool_calls=["weekly_sets_per_muscle"])  # fmt: skip


def test_launch_writes_rows_skips_unavailable_and_resumes(tmp_path: Path) -> None:
    _cases(tmp_path / "cases")
    cfg = _config(tmp_path)
    fake = FakeAnalyze()
    summary = agent_runs.launch(cfg, out_root=tmp_path / "out", analyze=fake, log=lambda _: None)
    assert summary["tier2/A"]["complete"] and summary["tier2/A"]["written"] == 3
    assert summary["tier2/B'"]["skipped"] and not (tmp_path / "out/E5/B_prime/t1_tier2/predictions.jsonl").read_text()
    rows = [json.loads(x) for x in (tmp_path / "out/E5/A/t1_tier2/predictions.jsonl").read_text().splitlines()]
    assert [r["case_id"] for r in rows] == ["c0", "c1", "c2"]
    assert ("c1", "knee feels fine", "A") in fake.calls and ("c0", None, "A") in fake.calls
    assert rows[0]["labels"]["hypotheses"][0]["hypothesis_label"] == "load_spike"

    again = FakeAnalyze()
    agent_runs.launch(cfg, out_root=tmp_path / "out", analyze=again, log=lambda _: None)
    assert [c for c in again.calls if c[2] == "A"] == []  # resume: nothing rerun


def test_torn_last_line_is_rerun(tmp_path: Path) -> None:
    _cases(tmp_path / "cases")
    cfg = _config(tmp_path, controllers=["A"])
    agent_runs.launch(cfg, out_root=tmp_path / "out", analyze=FakeAnalyze(), log=lambda _: None)
    pred = tmp_path / "out/E5/A/t1_tier2/predictions.jsonl"
    lines = pred.read_text().splitlines()
    pred.write_text("\n".join(lines[:2]) + "\n" + lines[2][:10], encoding="utf-8")  # crash while writing c2
    fake = FakeAnalyze()
    agent_runs.launch(cfg, out_root=tmp_path / "out", analyze=fake, log=lambda _: None)
    assert [c[0] for c in fake.calls] == ["c2"]
    assert len(pred.read_text().splitlines()) == 3


def test_changed_cases_refuse_the_same_run_id(tmp_path: Path) -> None:
    folder = _cases(tmp_path / "cases")
    cfg = _config(tmp_path, controllers=["A"])
    agent_runs.launch(cfg, out_root=tmp_path / "out", analyze=FakeAnalyze(), log=lambda _: None)
    (folder / "c0.csv").write_text("changed\n", encoding="utf-8")
    with pytest.raises(agent_runs.LaunchError, match="new run_id"):
        agent_runs.launch(cfg, out_root=tmp_path / "out", analyze=FakeAnalyze(), log=lambda _: None)


def test_timeout_and_crash_become_error_rows(tmp_path: Path) -> None:
    case = agent_runs.Case("x", tmp_path / "x.csv", None, "tier1")

    def slow(*_: Any) -> Answer:
        time.sleep(1)
        raise AssertionError("unreachable")

    def broken(*_: Any) -> Answer:
        raise RuntimeError("boom")

    assert agent_runs.run_case(case, "A", slow, 0.05)["error"] == "timeout"
    row = agent_runs.run_case(case, "A", broken, None)
    assert row["status"] == "error" and row["error"] == "RuntimeError: boom"


def test_controller_slug() -> None:
    assert agent_runs.controller_slug("B'") == "B_prime"


# ---------------------------------------------------------------- scoring


def _h(label: str, level: str, exercise: str | None = None, muscle: str | None = None) -> dict[str, Any]:
    return {"hypothesis_label": label, "evidence_level": level, "exercise_id": exercise, "muscle": muscle}


def _row(case: str, hyps: list[dict[str, Any]] | None, abstain: str = "none", status: str = "analysis",
         gate: str = "green", tools: list[str] | None = None) -> dict[str, Any]:  # fmt: skip
    labels = None if hyps is None else {"hypotheses": hyps, "abstention": {"abstain": abstain, "reasons": []}}
    return {"case_id": case, "status": status, "gate_level": gate, "labels": labels, "tool_calls": tools or [],
            "error": None}  # fmt: skip


def _truth(hyps: list[dict[str, Any]] | None, abstain: str = "none", outcome: str = "green", cluster: str = "k",
           confounder: bool = False) -> dict[str, Any]:  # fmt: skip
    analysis = None if hyps is None else {"hypotheses": hyps, "abstention": {"abstain": abstain, "reasons": []}}
    return {"gate_outcome": outcome, "analysis": analysis, "cluster_id": cluster, "has_confounder": confounder,
            "has_numeric_trap": False}  # fmt: skip


def test_score_hand_computed() -> None:
    truths = {
        # t1: gold {spike supported, stagnant Bench weak}; pred {spike weak, stagnant Bench weak, frequency supported}
        "t1": _truth([_h("load_spike", "supported"), _h("stagnant_load_progression", "weak", "Bench")], cluster="a",
                     confounder=True),
        # t2: red case, no analysis; the system also stops at red
        "t2": _truth(None, outcome="red", cluster="b"),
        # t3: gold full abstention; pred partial
        "t3": _truth([], abstain="full", cluster="b"),
    }  # fmt: skip
    rows = [
        _row("t1", [_h("load_spike", "weak"), _h("stagnant_load_progression", "weak", "Bench"),
                    _h("inconsistent_frequency", "supported")], tools=["a", "b"]),
        _row("t2", None, status="red", gate="red"),
        _row("t3", [], abstain="partial", gate="yellow"),
    ]  # fmt: skip
    m = agent_score.score(rows, truths, refs={"t1": {"tool_calls": ["b", "a"]}}, resamples=50)
    pt = m["all"]["point"]
    # lenient: tp 2 (spike, stagnant), fp 1 (frequency), fn 0 -> P 2/3, R 1, F1 0.8
    assert pt["hyp_lenient_f1"] == pytest.approx(0.8)
    # strict: tp 1 (stagnant), fp 2, fn 1 -> P 1/3, R 1/2, F1 0.4
    assert pt["hyp_strict_f1"] == pytest.approx(0.4)
    # abstention on t1, t3: t3 gold positive, pred positive -> tp 1; exact level only t1 (none = none)
    assert pt["abstention_recall"] == 1.0 and pt["abstention_precision"] == 1.0 and pt["abstention_exact"] == 0.5
    # gate: t1 green ok, t2 red ok, t3 truth green but predicted yellow
    assert pt["gate_accuracy"] == pytest.approx(2 / 3)
    assert m["gate_confusion"]["green"]["yellow"] == 1
    assert pt["tool_set_same_as_ref"] == 1.0  # same set, other order
    assert m["per_label"]["inconsistent_frequency"]["fp"] == 1
    assert m["subsets"]["has_confounder"]["cases"] == 1
    assert m["all"]["clusters"] == 2


def test_error_prediction_asserts_nothing_and_counts_as_full_abstention() -> None:
    truths = {"t": _truth([_h("load_spike", "supported")])}
    row = {"case_id": "t", "status": "error", "error": "timeout", "gate_level": None, "labels": None}
    pt = agent_score.score([row], truths, resamples=10)["all"]["point"]
    assert pt["hyp_lenient_f1"] == 0.0 and pt["error_rate"] == 1.0 and pt["timeout_rate"] == 1.0
    assert pt["abstention_precision"] == 0.0  # predicted full abstention, gold none


def test_score_cli(tmp_path: Path) -> None:
    truth = tmp_path / "truth"
    truth.mkdir()
    (truth / "t.ground-truth.json").write_text(json.dumps(_truth([_h("load_spike", "supported")])), encoding="utf-8")
    pred = tmp_path / "p.jsonl"
    pred.write_text(json.dumps(_row("t", [_h("load_spike", "supported")])) + "\n", encoding="utf-8")
    out = tmp_path / "eval"
    assert agent_score.main(["--pred", str(pred), "--truth", str(truth), "--out", str(out), "--resamples", "20"]) == 0
    assert json.loads((out / "metrics.json").read_text())["all"]["point"]["hyp_strict_f1"] == 1.0
    assert agent_score.main(["--pred", str(pred), "--truth", str(truth), "--out", str(out)]) == 2  # no overwrite
