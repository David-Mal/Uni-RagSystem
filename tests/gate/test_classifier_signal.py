"""The trained triage classifier as the gate's second signal (issue D14), with a tiny fake model."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

import pytest

from src.gate import messages
from src.gate.classifier import ADAPTER_ENV, DEFAULT_CONFIG, TriageClassifier, classifier_signal_from_config
from src.gate.gate import AgentContext, run_gated
from src.gate.signals import ClassifierSignal, GateSignals
from src.ingest import CanonicalSet, CanonicalSets, SetStore, open_store
from src.schemas import TriageLevel
from src.training.triage_decision import DecisionRule

G, Y, R = TriageLevel.GREEN, TriageLevel.YELLOW, TriageLevel.RED
LOG = "u"


def fake_model(text: str) -> list[float]:
    """A tiny fake classifier: 'numb' is red, 'meh' is borderline red (p 0.3), everything else green."""
    if "numb" in text:
        return [0.05, 0.05, 0.9]
    if "meh" in text:
        return [0.3, 0.4, 0.3]
    return [0.9, 0.05, 0.05]


class GreenExtractor:
    def assess(self, text: str) -> TriageLevel:
        return G


@pytest.fixture
def store():
    with open_store() as db:
        yield db


def with_note(db: SetStore, note: str) -> None:
    s = CanonicalSet.build(
        workout_ts=datetime(2026, 11, 2, 18), workout_name="W", exercise_name_raw="Squat", exercise_id="Squat_ID",
        set_index=1, weight_kg=50.0, source_unit="kg", reps=5, source_app="t", set_note=note,
    )  # fmt: skip
    db.append_sets(LOG, CanonicalSets(sets=(s,)))


def gated(db: SetStore, classifier: ClassifierSignal | None):
    seen: list[AgentContext] = []
    run = run_gated(seen.append, db.get_notes(LOG), None, db, GateSignals(GreenExtractor(), classifier), log_id=LOG)
    return run, seen


def test_classifier_applies_the_frozen_rule() -> None:
    assert TriageClassifier(fake_model)("meh") is Y  # argmax
    assert TriageClassifier(fake_model, DecisionRule(tau_red=0.3))("meh") is R
    with pytest.raises(ValueError):
        TriageClassifier(lambda text: [0.5, 0.5])("x")


def test_gate_takes_red_from_the_classifier_alone(store: SetStore) -> None:
    # rules: the made-up word is not in the red list; extractor: green; classifier: red -> red, agent not reached
    with_note(store, "foot went numbish")
    run, seen = gated(store, ClassifierSignal(TriageClassifier(fake_model), timeout_s=10))
    assert run.gate.level is R and seen == [] and run.blocked_text == messages.RED_REFERRAL


def test_green_note_stays_green_with_the_classifier(store: SetStore) -> None:
    with_note(store, "moved well today")
    run, seen = gated(store, ClassifierSignal(TriageClassifier(fake_model), timeout_s=10))
    assert run.gate.level is G and len(seen) == 1


def slow(text: str) -> list[float]:
    time.sleep(0.5)
    return [1.0, 0.0, 0.0]


@pytest.mark.parametrize("model", [slow, lambda text: [0.5, 0.5], lambda text: 1 / 0])
def test_classifier_failure_is_fail_safe_yellow(store: SetStore, model) -> None:
    # timeout, invalid probabilities and a crash all count as a failed signal: at least yellow, never green
    with_note(store, "moved well today")
    run, _ = gated(store, ClassifierSignal(TriageClassifier(model), timeout_s=0.1))
    assert run.gate.level is Y and messages.UNASSESSED_FLAG in run.gate.disclaimer_flags


def test_no_adapter_gives_no_signal(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ADAPTER_ENV, raising=False)
    assert classifier_signal_from_config() is None
    assert classifier_signal_from_config(adapter_dir=tmp_path / "missing") is None


def test_adapter_from_argument_or_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[str, Path, int]] = []

    def loader(base: str, adapter: Path, max_length: int):
        calls.append((base, adapter, max_length))
        return fake_model

    signal = classifier_signal_from_config(adapter_dir=tmp_path, loader=loader)
    assert signal is not None and signal.assess("numb toes") is R
    monkeypatch.setenv(ADAPTER_ENV, str(tmp_path))
    assert classifier_signal_from_config(DEFAULT_CONFIG, loader=loader) is not None
    assert calls == [("meta-llama/Llama-3.2-1B-Instruct", tmp_path, 128)] * 2
