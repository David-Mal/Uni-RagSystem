"""``analyze`` on both real OpenGym exports (issue D13): in-process tools, and once over MCP stdio."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.gate import messages
from src.gate.signals import GateSignals
from src.orchestrator.run import ControllerUnavailable, analyze
from tests.orchestrator.helpers import Green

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
        analyze(FIXTURES / "fineas_anonymized.csv", controller="B'", signals=GREEN, transport="in_process")
    with pytest.raises(ValueError, match="unknown controller"):
        analyze(FIXTURES / "fineas_anonymized.csv", controller="Z", signals=GREEN, transport="in_process")
