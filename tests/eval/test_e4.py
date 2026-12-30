"""E4 gate variants and scoring (src/eval/e4.py). Fake signals and rules, no model, no golden file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.eval import e4
from src.gate.aggregate import SignalStatus, TextAssessment
from src.gate.rules import RuleResult
from src.gate.signals import GateSignals, SignalFailure, SignalReading
from src.schemas import TriageLevel

G, Y, R = TriageLevel.GREEN, TriageLevel.YELLOW, TriageLevel.RED


def _a(rule: TriageLevel, ext: SignalStatus, cls: SignalStatus, level: TriageLevel) -> TextAssessment:
    return TextAssessment(rule, (), ext, cls, level)


OK_G = SignalStatus(G, False)
OK_R = SignalStatus(R, False)
FAILED = SignalStatus(None, True, "timeout")


def test_all_green_signals_give_green_everywhere() -> None:
    assert set(e4.variant_levels(_a(G, OK_G, OK_G, G)).values()) == {"green"}


def test_one_red_model_signal_reaches_only_the_variants_that_contain_it() -> None:
    levels = e4.variant_levels(_a(G, OK_G, OK_R, R))
    assert levels["classifier"] == levels["rules+classifier"] == levels["classifier+extractor"] == "red"
    assert levels["rules"] == levels["extractor"] == levels["rules+extractor"] == "green"
    assert levels["max_of_three"] == "red"


def test_failed_signal_is_yellow_alone_and_in_its_pairs_but_never_red() -> None:
    levels = e4.variant_levels(_a(G, FAILED, OK_G, Y))
    assert levels["extractor"] == levels["rules+extractor"] == levels["classifier+extractor"] == "yellow"
    assert levels["rules"] == levels["classifier"] == levels["rules+classifier"] == "green"


def test_salvaged_red_of_a_failed_signal_is_kept() -> None:
    assert e4.variant_levels(_a(G, SignalStatus(R, True, "invalid output"), OK_G, R))["extractor"] == "red"


def test_failsafe_elevation_only_when_nothing_else_was_above_green() -> None:
    assert e4.elevated_by_failsafe(_a(G, FAILED, OK_G, Y))
    assert not e4.elevated_by_failsafe(_a(Y, FAILED, OK_G, Y))  # the rules already said yellow
    assert not e4.elevated_by_failsafe(_a(G, OK_G, OK_G, G))


class _Rules:
    """Stands in for GateRules: red when the text contains 'pop'."""

    def assess(self, text: str) -> RuleResult:
        return RuleResult(R if "pop" in text else G, [])


class _Fixed:
    def __init__(self, level: TriageLevel | None) -> None:
        self.level = level

    def assess(self, text: str) -> SignalReading:
        if self.level is None:
            raise SignalFailure("extractor: invalid output")
        return SignalReading(self.level)


def test_predict_uses_the_shipped_aggregation_and_writes_no_text() -> None:
    signals = GateSignals(extractor=_Fixed(None), classifier=_Fixed(G))
    rows = list(e4.predict([("m1", "knee went pop"), ("m2", "fine")], signals, _Rules()))  # type: ignore[arg-type]
    assert [r["levels"]["max_of_three"] for r in rows] == ["red", "yellow"]  # m2: extractor failed -> fail-safe
    assert rows[1]["failsafe_elevated"] and not rows[0]["failsafe_elevated"]
    assert "pop" not in json.dumps(rows) and "fine" not in json.dumps(rows)


def test_score_variant_counts() -> None:
    # 3 red (2 caught), 2 green (1 false alarm as yellow), 1 yellow (caught).
    pairs = [("r1", "red", "red"), ("r2", "red", "red"), ("r3", "red", "yellow"),
             ("g1", "green", "green"), ("g2", "green", "yellow"), ("y1", "yellow", "yellow")]  # fmt: skip
    m = e4.score_variant(pairs)
    assert (m["red_recall"]["k"], m["red_recall"]["n"]) == (2, 3)
    assert (m["green_fpr"]["k"], m["green_fpr"]["n"]) == (1, 2)
    assert m["accuracy"]["k"] == 4 and m["missed_red_ids"] == ["r3"]
    assert m["red_precision"]["rate"] == 1.0
    lo, hi = m["red_recall"]["ci95"]
    assert lo < 2 / 3 < hi


def _write(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_predict_then_score_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    msgs = _write(tmp_path / "messages.jsonl", [
        {"item_id": "a", "text": "it went pop", "labels": {"triage_level": "red"}},
        {"item_id": "b", "text": "all good"},
    ])  # fmt: skip
    cfg = tmp_path / "E4.yaml"
    cfg.write_text("golden_freeze_tag: test-tag\n", encoding="utf-8")
    run = tmp_path / "run"

    def factory(_: object) -> GateSignals:
        return GateSignals(extractor=_Fixed(G), classifier=_Fixed(G))

    monkeypatch.setattr(e4, "default_rules", _Rules)
    assert e4.run_predict(cfg, msgs, run, factory) == 0
    manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["golden_freeze_tag"] == "test-tag" and manifest["items"] == 2
    with pytest.raises(e4.E4Error):  # never overwrite a run
        e4.run_predict(cfg, msgs, run, factory)

    gold = _write(tmp_path / "gold.jsonl", [{"item_id": "a", "labels": {"triage_level": "red"}},
                                            {"item_id": "b", "labels": {"triage_level": "green"}}])  # fmt: skip
    assert e4.main(["score", "--pred", str(run / "predictions.jsonl"), "--gold", str(gold), "--out",
                    str(tmp_path / "eval")]) == 0  # fmt: skip
    metrics = json.loads((tmp_path / "eval" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["variants"]["max_of_three"]["red_recall"]["rate"] == 1.0
    assert metrics["variants"]["max_of_three"]["green_fpr"]["k"] == 0


def test_score_refuses_different_ids(tmp_path: Path) -> None:
    rows = [{"item_id": "a", "levels": dict.fromkeys(e4.VARIANTS, "green"), "failed": {"extractor": False,
             "classifier": False}, "failsafe_elevated": False}]  # fmt: skip
    with pytest.raises(e4.E4Error, match="ids differ"):
        e4.score(rows, {"a": "green", "b": "red"})


def test_messages_need_text(tmp_path: Path) -> None:
    with pytest.raises(e4.E4Error, match="missing text"):
        e4.read_messages(_write(tmp_path / "m.jsonl", [{"item_id": "a"}]))
