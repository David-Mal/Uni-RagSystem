"""Independent arithmetic examples from public sections 1-6, no tool oracle."""

from dataclasses import replace
from datetime import timedelta

import pytest

from src.sim.indicators import comparable_sessions, strength_and_drift, sufficiency, weekly_volume, workload


def strength(rows, cfg, **kwargs):
    return strength_and_drift(rows, "Barbell_Bench_Press_-_Medium_Grip", cfg, **kwargs)


def test_independent_series_session_maxima_and_epley_formula(d12_rows, thresholds):
    rows = d12_rows((21, 14, 7, 0), sets=1)
    # Distinct max per series: 100x10 has higher raw Epley; 110x6@6
    # has higher adjusted Epley (rtf10). No special case for one rep.
    extra = tuple(replace(r, set_id=r.set_id + "extra", weight_kg=110, reps=6, rpe=6) for r in rows)
    rows = tuple(replace(r, reps=10, rpe=10) for r in rows) + extra
    result = strength(rows, thresholds)
    assert set(result["series"]["epley"].values()) == {100 * (1 + 10 / 30)}
    assert set(result["series"]["rpe_adjusted"].values()) == {110 * (1 + 10 / 30)}
    assert result["e1rm_sessions"] == 4 and result["e1rm_trend"] == "flat"
    single_rep = strength(d12_rows((21, 14, 7, 0), reps=1), thresholds)
    assert single_rep["e1rm_latest"] == pytest.approx(100 * (1 + 1 / 30))


def test_drift_independent_of_e1rm_ineligibility(d12_rows, thresholds):
    rows = tuple(replace(r, rpe=7 + i / 2) for i, r in enumerate(d12_rows((21, 14, 7, 0), sets=1, reps=11)))
    result = strength(rows, thresholds)
    assert result["e1rm_error"] == "insufficient_sessions"
    assert result["rpe_drift_slope"] == pytest.approx(0.5) and result["drift_trend"] == "up"
    assert result["e1rm_excluded"] == {"reps_gt_max": 4}


def test_rounded_load_group_uses_heaviest_raw_reference(d12_rows, thresholds):
    base = d12_rows((21, 14, 7, 0), sets=1)
    # Four values group to100.00. The raw maximum100.004 is the reference;
    # a raw94.9999 value is outside its lower boundary, although it rounds95.
    weights = (100.001, 100.002, 100.003, 100.004)
    rows = tuple(replace(r, weight_kg=w) for r, w in zip(base, weights))
    rows += (replace(base[0], set_id="public-edge", weight_kg=94.9999, rpe=1),)
    sessions, reference, _ = comparable_sessions(rows, thresholds)
    assert reference == 100.004 and sessions[base[0].at.date()] == 8
    # Equal occurrence counts choose the heavier rounded group.
    _, reference, _ = comparable_sessions(rows[:2] + tuple(replace(r, weight_kg=101.001) for r in rows[2:4]), thresholds)
    assert reference == 101.001


@pytest.mark.parametrize("boundary,inside", ((95, True), (105, True), (94.999, False), (105.001, False)))
def test_comparable_load_inclusive_bounds(d12_rows, thresholds, boundary, inside):
    rows = d12_rows((21, 14, 7, 0), sets=1)
    edge = replace(rows[-1], set_id="public-edge", weight_kg=boundary, rpe=10)
    sessions, _, _ = comparable_sessions((*rows, edge), thresholds)
    assert sessions[edge.at.date()] == (9 if inside else 8)


def test_calendar_sessions_failure_types_and_first_exclusion(d12_rows, thresholds):
    rows = d12_rows((21, 14, 7, 0), sets=1)
    failure = replace(rows[-1], set_id="failure", set_type="failure", reps=1)
    warmup = replace(rows[-1], set_id="warmup", set_type="warmup", failed=True, reps=0)
    failed = replace(rows[-1], set_id="failed", reps=0, weight_kg=0)
    missing = replace(rows[-1], set_id="missing", reps=None, weight_kg=0)
    result = strength((*rows, failure, warmup, failed, missing), thresholds)
    assert result["e1rm_sessions"] == 4
    assert result["e1rm_excluded"] == {"warmup": 1, "failed": 1, "missing_reps": 1}
    assert missing.working and failure.working and not failed.working


@pytest.mark.parametrize("history,load_allowed", ((34, False), (35, True)))
def test_history_boundary_is_inclusive_covered_days(d12_rows, thresholds, history, load_allowed):
    rows = d12_rows((history - 1, 21, 14, 7, 0))
    result = sufficiency(rows, thresholds)
    assert ("load_ratio" in result["allowed_analyses"]) == load_allowed


def test_ordered_reasons_and_no_redundant_comparable_check(d12_rows, thresholds):
    result = sufficiency(d12_rows((7, 0), rpe=None), thresholds)
    assert result["allowed_analyses"] == ("weekly_volume",)
    assert [r.split(" ")[0] for r in result["reasons"]] == ["History", "Maximum", "RPE"]
    assert result["reasons"][-1] == "RPE logged on 0 of 6 working sets; RPE drift not assessed"
    assert sufficiency((), thresholds)["reasons"] == ("0 matched exercises; at least 1 needed; no analysis",)


def test_window_days_41_and_42_and_calendar_date_merge(d12_rows, thresholds):
    rows = d12_rows((42, 41, 28, 14, 0), sets=1)
    result = sufficiency(rows, thresholds)
    assert result["window_working_sets"] == 4
    assert result["covered_days"] == 43
    same_date = replace(rows[-1], set_id="public-same-date", at=rows[-1].at + timedelta(hours=5))
    assert strength((*rows, same_date), thresholds)["e1rm_sessions"] == 4


def test_weekly_volume_primary_secondary_bodyweight_missing_reps_and_rpe(d12_rows, d12_exercises, thresholds):
    rows = tuple(replace(r, weight_kg=0, reps=None, rpe=None) for r in d12_rows(sets=3))
    result = weekly_volume(rows, d12_exercises, thresholds)
    assert result["means"]["chest"] == 3
    assert result["means"]["triceps"] == 1.5
    assert result["primary_muscles"] == ("chest",) and result["no_rpe"]
    short = weekly_volume(rows[-6:], d12_exercises, thresholds)
    assert short["means"]["chest"] == 1 and short["logged_weeks"] == 2


def test_weekly_volume_defaults_to_last_any_set_and_excludes_future(d12_rows, d12_exercises, thresholds):
    rows = d12_rows(sets=1)
    future = replace(rows[-1], set_id="public-future", at=rows[-1].at + timedelta(days=8), set_type="warmup")
    shifted = weekly_volume((*rows, future), d12_exercises, thresholds)
    assert shifted["logged_weeks"] == 5
    explicit = weekly_volume((*rows, future), d12_exercises, thresholds, as_of=rows[-1].at.date())
    assert explicit["logged_weeks"] == 6 and explicit["means"]["chest"] == 1


def test_uncoupled_load_windows_and_zero_denominator(d12_rows, thresholds):
    rows = d12_rows((35, 34, 8, 7, 6, 0), sets=1, reps=1)
    result = workload(rows, thresholds)
    assert result["acute_load"] == 200 and result["chronic_load_weekly"] == 75
    assert result["acute_chronic_ratio"] == pytest.approx(200 / 75)
    zero_chronic = workload(d12_rows((35, 0), sets=1), thresholds)
    assert zero_chronic["chronic_load_weekly"] == 0
    assert zero_chronic["flag"] == "chronic_zero_ratio_undefined" and "acute_chronic_ratio" not in zero_chronic


def test_load_eligibility_history_and_exclusion_scope(d12_rows, thresholds):
    rows = d12_rows((35, 34, 7, 0), sets=1, rpe=None)
    assert workload(rows, thresholds)["acute_load"] == 500
    assert workload(rows, thresholds, metric="rpe_weighted")["error"] == "no_valid_sets"
    invalid = tuple(replace(r, set_type="warmup", failed=True) for r in rows)
    result = workload((*rows, *invalid), thresholds)
    assert result["excluded"] == {"warmup": 3}  # day35 ignored
    assert workload(rows[2:], thresholds)["error"] == "insufficient_history"
    assert workload(rows, thresholds, metric="invented")["error"] == "invalid_metric"


def test_invalid_arguments_and_future_only_exercise(d12_rows, thresholds):
    rows = d12_rows(sets=1)
    assert strength_and_drift(rows, "unknown", thresholds, bodyweight=0) == {"error": "invalid_bodyweight"}
    assert strength_and_drift(rows, "unknown", thresholds)["e1rm_error"] == "unknown_exercise"
    result = strength(rows, thresholds, as_of=rows[0].at.date() - timedelta(days=1))
    assert result["e1rm_error"] == "insufficient_sessions" and result["drift_error"] == "rpe_missing"


@pytest.mark.parametrize("step,expected", ((0.1, "flat"), (0.1001, "up"), (-0.1, "flat"), (-0.1001, "down")))
def test_drift_flat_band(d12_rows, thresholds, step, expected):
    rows = tuple(replace(r, rpe=8 + i * step) for i, r in enumerate(d12_rows(sets=1)))
    assert strength(rows, thresholds)["drift_trend"] == expected


def test_strength_flat_percentage_band(d12_rows, thresholds):
    step = 0.5 / (1 - 0.5 * 2.5 / 100)  # 100 * slope / mean = 0.5 for six weekly weights.
    rows = tuple(replace(r, weight_kg=100 + i * step) for i, r in enumerate(d12_rows(sets=1)))
    assert strength(rows, thresholds)["e1rm_trend"] == "flat"
    rising = tuple(replace(r, weight_kg=100 + i * (step + 0.01)) for i, r in enumerate(rows))
    assert strength(rising, thresholds)["e1rm_trend"] == "up"


def test_incomplete_week_trend_uses_valued_muscle_weeks_only(d12_rows, d12_exercises, thresholds):
    # Sunday anchor shifted to Wednesday: current 1, preceding3/3 -> flat
    # when the unfinished week is excluded. Empty other-muscle weeks aren't zero-valued chest cells.
    rows = d12_rows((21, 14), sets=3)
    last = replace(d12_rows((0,), sets=1)[0], at=d12_rows()[-1].at - timedelta(days=4))
    result = weekly_volume((*rows, last), d12_exercises, thresholds)
    assert result["trends"]["chest"] == "flat"


@pytest.mark.parametrize("rpe", (0, 0.99, 10.01, 12))
def test_invalid_indicator_rpe_treated_as_missing_everywhere(d12_rows, d12_exercises, thresholds, rpe):
    rows = d12_rows(rpe=rpe)
    assert strength(rows, thresholds)["drift_error"] == "rpe_missing"
    assert sufficiency(rows, thresholds)["rpe_logged_sets"] == 0
    assert weekly_volume(rows, d12_exercises, thresholds)["means"]["chest"] == 3
    assert "error" not in workload(rows, thresholds)
