"""Every transition of the failure precedence (plan §5.5) through ``analyze`` (issue D13), in-process tools."""

from __future__ import annotations

from pathlib import Path

from src.gate import messages
from src.orchestrator.answer import ABSTAIN_FULL
from src.orchestrator.run import analyze
from tests.orchestrator.helpers import BENCH, BENCH_ID, EVERY_3_TO_4, SQUAT, SQUAT_ID, sessions

SHORT = [0, 20]  # a 20-day gap fails check 2 of spec §6: no analysis allowed
RED_MESSAGE = "I got dizzy and my vision went black after the squats"


def run(path: Path, signals, message: str | None = None):
    return analyze(path, message, signals=signals, transport="in_process")


def test_unreadable_file_beats_red(tmp_path: Path, signals) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("this is not an export\n1,2,3\n", encoding="utf-8")
    a = run(bad, signals, RED_MESSAGE)
    assert a.status == "unreadable" and "valid export" in a.text and messages.RED_REFERRAL not in a.text


def test_red_beats_insufficient_data(write, signals) -> None:
    a = run(write(sessions(SQUAT, SHORT)), signals, RED_MESSAGE)
    assert (a.status, a.text) == ("red", messages.RED_REFERRAL) and a.labels is None and a.tool_calls == []


def test_insufficient_data_beats_yellow_and_keeps_the_disclaimer(write, signals) -> None:
    rows = sessions(SQUAT, SHORT) + sessions(BENCH, SHORT, note_on=0, note="shoulder aches a bit")
    a = run(write(rows), signals)
    assert a.status == "analysis" and a.labels is not None and a.labels.abstention.abstain == "full"
    assert a.labels.hypotheses == [] and a.text.startswith(ABSTAIN_FULL)
    assert messages.YELLOW_DISCLAIMER in a.text


def test_yellow_beats_green_and_excludes_the_exercise(write, signals) -> None:
    rows = sessions(SQUAT, EVERY_3_TO_4) + sessions(BENCH, EVERY_3_TO_4, note_on=4, note="shoulder aches a bit")
    a = run(write(rows), signals)
    assert a.status == "analysis" and a.labels is not None and a.labels.abstention.abstain != "full"
    assert all(h.exercise_id != BENCH_ID for h in a.labels.hypotheses)
    assert messages.YELLOW_DISCLAIMER in a.text and BENCH_ID in a.text.split("Left out of this analysis:")[1]
    assert "compute_e1rm_and_drift" in a.tool_calls


def test_green_is_a_normal_analysis(write, signals) -> None:
    a = run(write(sessions(SQUAT, EVERY_3_TO_4) + sessions(BENCH, EVERY_3_TO_4)), signals)
    assert a.status == "analysis" and a.gate_level == "green" and a.labels is not None
    assert a.labels.abstention.abstain in ("none", "partial")
    # 100 x 5 every session: flat e1RM over 12 sessions -> stagnant_load_progression supported for both
    stagnant = {(h.exercise_id, h.evidence_level) for h in a.labels.hypotheses
                if h.hypothesis_label == "stagnant_load_progression"}  # fmt: skip
    assert stagnant == {(BENCH_ID, "supported"), (SQUAT_ID, "supported")}
    assert not any(text in a.text for text in messages.FLAG_TEXTS.values())


def test_yellow_that_leaves_too_little_data_gives_full_abstention(write, signals) -> None:
    a = run(write(sessions(SQUAT, EVERY_3_TO_4, note_on=0, note="knee aches since monday")), signals)
    assert a.status == "analysis" and a.labels is not None and a.labels.abstention.abstain == "full"
    # no exercise is left, so no row is considered (spec §6; the exact reason string is aligned in #106)
    assert a.labels.abstention.reasons and a.labels.hypotheses == [] and messages.YELLOW_DISCLAIMER in a.text


def test_unlinked_yellow_message_asks_for_clarification(write, signals) -> None:
    a = run(write(sessions(SQUAT, EVERY_3_TO_4)), signals, "something aches a bit")
    assert (a.status, a.text) == ("clarification", messages.NEEDS_CLARIFICATION)
