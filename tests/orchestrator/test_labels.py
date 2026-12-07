"""The worked examples of spec §8.4, one per label, on hand-written tool outputs (issue D12)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from src.orchestrator.labels import RuleInputs, abstention, assert_hypotheses
from src.tools.common import load_indicator_config

CFG = load_indicator_config()
ALL = ["e1rm_trend", "rpe_drift", "weekly_volume", "load_ratio"]


def values(**named: float) -> list[dict[str, Any]]:
    return [{"value_id": f"v_{n}_{i:04d}", "name": n, "value": v} for i, (n, v) in enumerate(named.items(), start=1)]


def suff(allowed: list[str] = ALL, gap: int = 4, rpe: int = 0, sets: int = 18, reasons: list[str] | None = None):
    return {"sufficient": bool(allowed), "allowed_analyses": allowed, "reasons": reasons or [],
            "values": values(largest_gap_days=gap, rpe_logged_sets=rpe, window_working_sets=sets)}  # fmt: skip


def labels(**kw: Any) -> list[tuple[str, str, str | None]]:
    i = RuleInputs(sufficiency=kw.pop("sufficiency", suff()), config=CFG, **kw)
    return [(a.hypothesis_label.value, a.evidence_level.value, a.exercise_id or a.muscle) for a in assert_hypotheses(i)]


def e1rm(trend: str | None, sessions: int = 4, drift: str | None = None, e1rm_error: bool = False):
    r: dict[str, Any] = {"values": values(e1rm_slope=0.0, e1rm_sessions=sessions, rpe_drift_slope=0.5),
                         "trend": None if e1rm_error else trend, "drift_trend": drift,
                         "e1rm_error": {"code": "insufficient_sessions", "message": ""} if e1rm_error else None,
                         "drift_error": None if drift else {"code": "rpe_missing", "message": ""}}  # fmt: skip
    return r


def test_1_volume() -> None:
    weekly = {"values": values(weekly_sets_mean_chest=3.0, weekly_sets_mean_shoulders=1.5, weekly_sets_mean_triceps=1.5)}
    got = labels(weekly=weekly, primary_muscles=frozenset({"chest"}), logged_weeks=6)
    assert got == [("insufficient_weekly_volume", "supported", "chest")]
    weekly = {"values": values(weekly_sets_mean_chest=1.0)}
    got = labels(weekly=weekly, primary_muscles=frozenset({"chest"}), logged_weeks=2)
    assert got == [("insufficient_weekly_volume", "insufficient", "chest")]
    assert labels(weekly={"values": values(weekly_sets_mean_chest=4.0)}, primary_muscles=frozenset({"chest"}),
                  logged_weeks=6) == [("insufficient_weekly_volume", "weak", "chest")]  # fmt: skip
    assert labels(weekly={"values": values(weekly_sets_mean_chest=8.0)}, primary_muscles=frozenset({"chest"}),
                  logged_weeks=6) == []  # fmt: skip


def test_2_fatigue() -> None:
    assert ("fatigue_accumulation", "supported", "Squat") in labels(e1rm={"Squat": e1rm("flat", drift="up")})
    assert ("fatigue_accumulation", "weak", "Squat") in labels(e1rm={"Squat": e1rm("up", drift="up")})
    assert ("fatigue_accumulation", "weak", "Squat") in labels(e1rm={"Squat": e1rm(None, drift="up", e1rm_error=True)})
    assert not [x for x in labels(e1rm={"Squat": e1rm("flat", drift="flat")}) if x[0] == "fatigue_accumulation"]
    # focus exercise, drift not computed, e1RM flat -> insufficient; not the focus -> nothing
    focus = labels(e1rm={"Squat": e1rm("flat")}, focus_exercise="Squat")
    assert ("fatigue_accumulation", "insufficient", "Squat") in focus
    assert not [x for x in labels(e1rm={"Squat": e1rm("flat")}) if x[0] == "fatigue_accumulation"]


def test_3_stagnation() -> None:
    assert labels(e1rm={"Squat": e1rm("flat", sessions=6)}) == [("stagnant_load_progression", "supported", "Squat")]
    assert labels(e1rm={"Squat": e1rm("flat", sessions=4)}) == [("stagnant_load_progression", "weak", "Squat")]
    assert labels(e1rm={"Squat": e1rm("down", sessions=9)}) == [("stagnant_load_progression", "weak", "Squat")]
    assert labels(e1rm={"Squat": e1rm("up")}) == []
    assert ("stagnant_load_progression", "insufficient", "Squat") in labels(
        e1rm={"Squat": e1rm(None, e1rm_error=True)}, focus_exercise="Squat"
    )


@pytest.mark.parametrize(("acute", "chronic", "level"), [(1300, 275, "supported"), (1400, 1000, "weak"), (1200, 1000, None)])
def test_4_load_spike(acute: float, chronic: float, level: str | None) -> None:
    load = {"values": values(acute_load=acute, chronic_load_weekly=chronic, acute_chronic_ratio=acute / chronic)}
    assert labels(load=load) == ([("load_spike", level, None)] if level else [])
    assert labels(load=load, sufficiency=suff(["weekly_volume"])) == []  # load_ratio blocked


@pytest.mark.parametrize(("gap", "level"), [(10, "supported"), (8, "weak"), (7, None)])
def test_5_frequency(gap: int, level: str | None) -> None:
    assert labels(sufficiency=suff(gap=gap)) == ([("inconsistent_frequency", level, None)] if level else [])


def test_6_logging_quality() -> None:
    assert labels(ingest_flags=["unit_mix"]) == [("logging_quality_issue", "supported", None)]
    assert labels(sufficiency=suff(rpe=6, sets=18)) == [("logging_quality_issue", "weak", None)]
    assert labels(sufficiency=suff(rpe=0, sets=18)) == []  # no RPE at all: an abstention reason, not a label
    assert labels(sufficiency=suff(rpe=9, sets=18)) == []
    assert labels(ingest_flags=["changed_workout"]) == []


def test_7_confounder() -> None:
    as_of = date(2026, 11, 30)
    recent = [(date(2026, 11, 24), "slept badly before this one")]
    early = [(date(2026, 11, 2), "flight back from the conference")]
    assert labels(notes=recent, as_of=as_of) == [("confounder_present", "supported", None)]
    assert labels(notes=early, as_of=as_of) == [("confounder_present", "weak", None)]
    assert labels(notes=[(date(2026, 11, 24), "slept well, felt sharp")], as_of=as_of) == []
    assert labels(message="I'm on a business trip this week", as_of=as_of) == [("confounder_present", "supported", None)]
    assert labels(notes=[(date(2026, 11, 24), "sick PR today")], as_of=as_of) == []  # gym slang is not a term


def test_order_and_abstention() -> None:
    got = labels(e1rm={"Squat": e1rm("flat", sessions=6, drift="up")}, ingest_flags=["unit_mix"],
                 sufficiency=suff(gap=10))  # fmt: skip
    assert [g[0] for g in got] == ["fatigue_accumulation", "stagnant_load_progression", "inconsistent_frequency",
                                   "logging_quality_issue"]  # fmt: skip
    assert labels(sufficiency=suff([], reasons=["x"]), ingest_flags=["unit_mix"]) == []
    assert abstention(suff([], reasons=["x"])).model_dump() == {"abstain": "full", "reasons": ["x"]}
    assert abstention(suff(reasons=["r"])).abstain == "partial" and abstention(suff()).abstain == "none"
    assert abstention(suff(), verified_claims=0).model_dump() == {"abstain": "full", "reasons": ["no verified claim"]}
