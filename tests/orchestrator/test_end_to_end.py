"""``analyze`` on both real OpenGym exports (issue D13): in-process tools, and once over MCP stdio."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.gate import messages
from src.gate.signals import GateSignals
from src.orchestrator import controller_b_prime
from src.orchestrator.run import ControllerUnavailable, analyze
from tests.orchestrator.helpers import BENCH, BENCH_ID, EVERY_3_TO_4, SQUAT, SQUAT_ID, Green, sessions

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "opengym"
GREEN = GateSignals(Green(), Green())


@pytest.mark.parametrize("name", ["david", "fineas"])
def test_real_export_gives_a_verified_answer(name: str) -> None:
    a = analyze(FIXTURES / f"{name}_anonymized.csv", signals=GREEN, transport="in_process")
    assert a.status == "analysis" and a.labels is not None and a.verification == "verified"
    assert a.labels.abstention.abstain == "partial"  # no RPE in the real exports: drift is not assessed
    assert any("RPE" in r for r in a.labels.abstention.reasons) and a.labels.hypotheses
    assert a.tool_calls[:2] == ["ingest_workout_log", "check_data_sufficiency"]
    assert not any(h.hypothesis_label == "fatigue_accumulation" and h.evidence_level != "insufficient"
                   for h in a.labels.hypotheses)  # fmt: skip


def test_without_models_the_fail_safe_still_answers() -> None:
    # no trained model: every note is unassessed -> yellow, its exercises are left out, the answer says so
    a = analyze(FIXTURES / "david_anonymized.csv", signals=GateSignals(), transport="in_process")
    assert a.status == "analysis" and a.gate_level == "yellow"
    assert messages.UNASSESSED_NOTE in a.text and messages.YELLOW_DISCLAIMER in a.text


def test_over_mcp_stdio() -> None:
    a = analyze(FIXTURES / "fineas_anonymized.csv", signals=GREEN)
    b = analyze(FIXTURES / "fineas_anonymized.csv", signals=GREEN, transport="in_process")
    assert a.status == "analysis" and a.labels == b.labels and a.text == b.text


def test_planned_and_unknown_controllers() -> None:
    with pytest.raises(ControllerUnavailable):
        analyze(FIXTURES / "fineas_anonymized.csv", controller="C", signals=GREEN, transport="in_process")
    with pytest.raises(ValueError, match="unknown controller"):
        analyze(FIXTURES / "fineas_anonymized.csv", controller="Z", signals=GREEN, transport="in_process")


def _plan(monkeypatch, plan, exercises):
    def select(prompt, schema):
        assert "full" in schema["properties"]["plan"]["enum"]
        return json.dumps({"plan": plan, "exercise_ids": exercises})

    monkeypatch.setattr(controller_b_prime, "controller_model", lambda: (None, None))
    monkeypatch.setattr(controller_b_prime, "make_plan_selector", lambda *args, **kwargs: select)


@pytest.mark.parametrize("plan", ["full", "unknown"])
def test_full_plan_and_fallback_match_controller_a(write, signals, monkeypatch, plan) -> None:
    _plan(monkeypatch, plan, [BENCH_ID, SQUAT_ID])
    path = write(sessions(BENCH, EVERY_3_TO_4) + sessions(SQUAT, EVERY_3_TO_4))
    a = analyze(path, signals=signals, transport="in_process")
    b = analyze(path, controller="B'", signals=signals, transport="in_process")
    assert b.plan == "full" and b.used_fallback == (plan == "unknown")
    assert b.stop_reason == "finished" and b.verification == "verified"
    assert b.labels == a.labels and b.text == a.text and b.tool_calls == a.tool_calls


def test_strength_plan_uses_selected_exercise_and_d12_rules(write, signals, monkeypatch) -> None:
    question = "Is my bench press progressing?"

    def select(prompt, schema):
        assert question in prompt
        assert set(schema["properties"]["exercise_ids"]["items"]["enum"]) == {BENCH_ID, SQUAT_ID}
        return json.dumps({"plan": "strength_trend", "exercise_ids": [BENCH_ID]})

    monkeypatch.setattr(controller_b_prime, "controller_model", lambda: (None, None))
    monkeypatch.setattr(controller_b_prime, "make_plan_selector", lambda *args, **kwargs: select)
    rows = sessions(BENCH, EVERY_3_TO_4) + sessions(SQUAT, EVERY_3_TO_4, note_on=0, note="illness")
    b = analyze(write(rows), question, controller="B'", signals=signals, transport="in_process")
    assert b.verification == "verified" and b.plan == "strength_trend"
    assert b.tool_calls[:4] == [
        "ingest_workout_log", "check_data_sufficiency", "check_data_sufficiency", "compute_e1rm_and_drift",
    ]
    assert set(b.tool_calls[4:]) == {"retrieve_knowledge"}
    assert all(h.exercise_id == BENCH_ID for h in b.labels.hypotheses)
    assert any(h.hypothesis_label == "stagnant_load_progression" and h.evidence_level == "supported"
               and h.value_ids for h in b.labels.hypotheses)


def test_plan_cannot_restore_an_excluded_exercise(write, signals, monkeypatch) -> None:
    _plan(monkeypatch, "full", [SQUAT_ID])
    rows = sessions(BENCH, EVERY_3_TO_4) + sessions(SQUAT, EVERY_3_TO_4, note_on=0, note="knee aches since monday")
    b = analyze(write(rows), controller="B'", signals=signals, transport="in_process")
    assert b.gate_level == "yellow" and b.stop_reason == "invalid_exercise"
    assert b.tool_calls == ["ingest_workout_log", "check_data_sufficiency"]
    assert b.labels.abstention.abstain == "full" and not b.labels.hypotheses


def test_insufficient_log_stops_before_plan_model_load(write, signals, monkeypatch) -> None:
    monkeypatch.setattr(controller_b_prime, "controller_model", lambda: pytest.fail("loaded the model"))
    b = analyze(write(sessions(BENCH, [0, 20])), controller="B'", signals=signals, transport="in_process")
    assert b.labels.abstention.abstain == "full" and b.plan is None
    assert b.stop_reason == "abstained"
