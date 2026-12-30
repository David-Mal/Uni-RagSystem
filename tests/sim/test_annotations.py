"""D12 boundaries using only public independently constructed synthetic rows."""

from dataclasses import replace
from datetime import timedelta

import pytest

from src.sim.annotations import AnnotationContext, AssessedNote, HumanCorrection, QualityFlag, derive_annotations, map_evidence_ids
from src.sim.eligibility import EligibilityPolicy
from src.sim.schema import thaw_json

PRESS = "Barbell_Bench_Press_-_Medium_Grip"
SQUAT = "Barbell_Full_Squat"


def annotate(rows, exercises, cfg, context=None, **kwargs):
    return derive_annotations(rows, exercises, cfg, context or AnnotationContext("green"),
                              scenario_id="public-case", cluster_id="public-family", seed=7,
                              injected_parameters={"public_fixture_intent": "not an expected label"}, **kwargs)


def levels(truth, label):
    return [(h.exercise_id, h.muscle, h.evidence_level) for h in truth.analysis.hypotheses if h.hypothesis_label == label]


@pytest.mark.parametrize("sets,days,level", ((3, (35, 28, 21, 14, 7, 0), "supported"),
    (4, (35, 28, 21, 14, 7, 0), "weak"), (8, (35, 28, 21, 14, 7, 0), None), (3, (7, 0), "insufficient")))
def test_volume_bands_logged_week_override_and_primary_scope(d12_rows, d12_exercises, thresholds, sets, days, level):
    result = annotate(d12_rows(days, sets=sets), d12_exercises, thresholds)
    assert levels(result, "insufficient_weekly_volume") == ([] if level is None else [(None, "chest", level)])
    assert not any(h.muscle in ("triceps", "shoulders") for h in result.analysis.hypotheses)


@pytest.mark.parametrize("pattern,expected", (("flat", "supported"), ("down", "supported"), ("up", "weak"), ("error", "weak")))
def test_fatigue_requires_independent_up_drift(d12_rows, d12_exercises, thresholds, pattern, expected):
    rows = d12_rows((35, 28, 21, 14, 7, 0), sets=1)
    rows = tuple(replace(r, rpe=7 + i / 2, reps=11 if pattern == "error" else 5,
                         weight_kg=100 + (i if pattern == "up" else -i if pattern == "down" else 0)) for i, r in enumerate(rows))
    result = annotate(rows, d12_exercises, thresholds)
    assert levels(result, "fatigue_accumulation") == [(PRESS, None, expected)]
    refs = next(h.value_ids for h in result.analysis.hypotheses if h.hypothesis_label == "fatigue_accumulation")
    assert len(refs) == (1 if pattern == "error" else 2)


@pytest.mark.parametrize("rpe", (8, None))
def test_flat_drift_not_asserted_and_missing_drift_insufficient_only_focus(d12_rows, d12_exercises, thresholds, rpe):
    rows = (*d12_rows(rpe=rpe), *d12_rows(exercise=SQUAT, rpe=rpe))
    result = annotate(rows, d12_exercises, thresholds)
    assert levels(result, "fatigue_accumulation") == ([] if rpe else [(PRESS, None, "insufficient")])
    assert len(levels(result, "stagnant_load_progression")) == 2
    assert result.provenance["eligibility_policy"]["status"] == "provisional"


@pytest.mark.parametrize("sessions,level", ((3, "insufficient"), (4, "weak"), (5, "weak"), (6, "supported")))
def test_stagnation_session_count_boundaries(d12_rows, d12_exercises, thresholds, sessions, level):
    result = annotate(d12_rows(tuple(reversed(range(0, sessions * 7, 7)))), d12_exercises, thresholds)
    assert levels(result, "stagnant_load_progression") == [(PRESS, None, level)]


def test_provisional_population_keeps_underpowered_focus_and_other_exercises(d12_rows, d12_exercises, thresholds):
    rows = (*d12_rows(), *d12_rows((7, 0), sets=1, exercise=SQUAT))
    result = annotate(rows, d12_exercises, thresholds, AnnotationContext("green", linked_exercise_id=SQUAT))
    assert (SQUAT, None, "insufficient") in levels(result, "stagnant_load_progression")
    nonfocus = annotate(rows, d12_exercises, thresholds)
    assert not any(e == SQUAT for e, _, _ in levels(nonfocus, "stagnant_load_progression"))
    with pytest.raises(ValueError, match="David"):
        EligibilityPolicy().require_final_decision()


@pytest.mark.parametrize("linked", [None, PRESS, SQUAT])
def test_focus_provenance_distinguishes_excluded_link_from_no_link(d12_rows, d12_exercises, thresholds, linked):
    rows = (*d12_rows(rpe=None), *d12_rows(exercise=SQUAT, sets=5))
    result = annotate(rows, d12_exercises, thresholds, AnnotationContext("yellow", frozenset({PRESS}), linked))
    assert result.provenance["focus_selection"] == {
        "linked_exercise_id": linked, "selected_exercise_id": PRESS,
        "method": "linked" if linked == PRESS else "most_working_sets_then_alphabetical",
        "provisional_ineligible_link_fallback": linked == SQUAT,
    }
    assert result.provenance["eligibility_policy"]["status"] == "provisional"
    assert levels(result, "fatigue_accumulation") == [(PRESS, None, "insufficient")]


@pytest.mark.parametrize("ratio,expected", ((1.299, None), (1.3, "weak"), (1.499, "weak"), (1.5, "supported"), (2, "supported")))
def test_load_spike_uncoupled_ratio_boundaries(d12_rows, d12_exercises, thresholds, ratio, expected):
    rows = d12_rows(sets=1, reps=1)
    rows = (*rows[:-1], replace(rows[-1], weight_kg=100 * ratio))
    result = annotate(rows, d12_exercises, thresholds)
    assert levels(result, "load_spike") == ([] if expected is None else [(None, None, expected)])


def test_no_ratio_never_becomes_insufficient_spike(d12_rows, d12_exercises, thresholds):
    for days in ((7, 0), (35, 0)):
        result = annotate(d12_rows(days), d12_exercises, thresholds)
        assert levels(result, "load_spike") == []


@pytest.mark.parametrize("gap,expected", ((7, None), (8, "weak"), (10, "supported"), (14, "supported"), (15, "full")))
def test_frequency_gaps_7_8_10_14_15(d12_rows, d12_exercises, thresholds, gap, expected):
    days = (35, 28, 21, 15, 0) if gap == 15 else tuple(sorted({35, 28, 21, 14, gap, 0}, reverse=True))
    result = annotate(d12_rows(days), d12_exercises, thresholds)
    if expected == "full":
        assert result.analysis.abstention.abstain == "full" and not result.analysis.hypotheses
    else:
        assert levels(result, "inconsistent_frequency") == ([] if expected is None else [(None, None, expected)])


@pytest.mark.parametrize("coverage,expected", ((0, None), (1/3, "weak"), (0.5, None), (1, None)))
def test_rpe_coverage_quality_and_abstention_are_distinct(d12_rows, d12_exercises, thresholds, coverage, expected):
    rows = d12_rows()
    rows = tuple(replace(r, rpe=8 if i < round(coverage * len(rows)) else None) for i, r in enumerate(rows))
    result = annotate(rows, d12_exercises, thresholds)
    assert levels(result, "logging_quality_issue") == ([] if expected is None else [(None, None, expected)])
    if coverage < 0.5:
        assert result.analysis.abstention.abstain == "partial"


@pytest.mark.parametrize("code", ("unit_mix", "implausible_weight", "implausible_rpe", "duplicate_set"))
def test_configured_ingest_flags_supported_without_numeric_ids(d12_rows, d12_exercises, thresholds, code):
    result = annotate(d12_rows(), d12_exercises, thresholds, flags=(QualityFlag(code),))
    entry = next(h for h in result.analysis.hypotheses if h.hypothesis_label == "logging_quality_issue")
    assert entry.evidence_level == "supported" and entry.value_ids == ()


@pytest.mark.parametrize("age,assessed,exercise,expected", (
    (0, True, PRESS, "supported"), (14, True, PRESS, "supported"), (15, True, PRESS, "weak"),
    (41, True, PRESS, "weak"), (42, True, PRESS, None), (-1, True, PRESS, None),
    (0, False, PRESS, None), (0, True, SQUAT, None),
))
def test_confounder_window_assessment_and_yellow_scope(d12_rows, d12_exercises, thresholds, age, assessed, exercise, expected):
    rows = d12_rows()
    note = AssessedNote("public-note", "PUBLIC SYNTHETIC TEST ONLY: travel.", rows[-1].at.date() - timedelta(days=age), exercise, assessed)
    result = annotate(rows, d12_exercises, thresholds, AnnotationContext("yellow", frozenset({PRESS})), notes=(note,))
    assert levels(result, "confounder_present") == ([] if expected is None else [(None, None, expected)])


def test_whole_words_message_recency_and_recorded_negation_correction(d12_rows, d12_exercises, thresholds):
    rows = d12_rows()
    def message(text):
        return AssessedNote("public-message", "PUBLIC SYNTHETIC TEST ONLY: " + text, None, None, is_message=True)
    assert not levels(annotate(rows, d12_exercises, thresholds, notes=(message("travelogue"),)), "confounder_present")
    note = message("no TRAVEL")
    matched = annotate(rows, d12_exercises, thresholds, notes=(note,))
    assert levels(matched, "confounder_present") == [(None, None, "supported")]
    correction = HumanCorrection(note.note_id, "negated_confounder", "PUBLIC SYNTHETIC REVIEW FIXTURE", "2031-01-01", "Synthetic negation correction")
    corrected = annotate(rows, d12_exercises, thresholds, notes=(note,), corrections=(correction,))
    assert not levels(corrected, "confounder_present")
    assert corrected.provenance["human_corrections"][0]["kind"] == "negated_confounder"
    with pytest.raises(ValueError, match="excluded/unassessed"):
        annotate(rows, d12_exercises, thresholds, notes=(replace(note, assessed=False),), corrections=(correction,))


def test_unit_contradiction_requires_recorded_human_correction(d12_rows, d12_exercises, thresholds):
    note = AssessedNote("public-note", "PUBLIC SYNTHETIC TEST FIXTURE: unit contradiction", d12_rows()[-1].at.date(), PRESS)
    assert not levels(annotate(d12_rows(), d12_exercises, thresholds, notes=(note,)), "logging_quality_issue")
    correction = HumanCorrection(note.note_id, "unit_contradiction", "PUBLIC SYNTHETIC REVIEW FIXTURE", "2031-01-01", "Fixture tests a declared human correction")
    result = annotate(d12_rows(), d12_exercises, thresholds, notes=(note,), corrections=(correction,))
    assert levels(result, "logging_quality_issue") == [(None, None, "supported")]


@pytest.mark.parametrize("gate", ("red", "unreadable"))
def test_gate_outcomes_never_create_analysis_results(d12_rows, d12_exercises, thresholds, gate):
    result = annotate(d12_rows(), d12_exercises, thresholds, AnnotationContext(gate))
    assert result.analysis is None and not result.values


def test_yellow_exclusions_affect_all_metrics_flags_focus_and_volume(d12_rows, d12_exercises, thresholds):
    rows = (*d12_rows(), *d12_rows(exercise=SQUAT, sets=10))
    result = annotate(rows, d12_exercises, thresholds, AnnotationContext("yellow", frozenset({PRESS}), SQUAT),
                      flags=(QualityFlag("unit_mix", SQUAT),))
    assert all(h.exercise_id in (None, PRESS) and h.muscle in (None, "chest") for h in result.analysis.hypotheses)
    assert not levels(result, "logging_quality_issue")
    assert sum(v.value for v in result.values if v.name == "window_working_sets") == 18


def test_no_verified_claim_is_full_and_empty(d12_rows, d12_exercises, thresholds):
    result = annotate(d12_rows(), d12_exercises, thresholds, AnnotationContext("green", no_verified_claim=True))
    assert result.analysis.abstention.reasons == ("no verified claim",) and result.analysis.hypotheses == ()


def test_evidence_mapping_requires_actual_external_inventory(d12_rows, d12_exercises, thresholds):
    result = annotate(d12_rows(), d12_exercises, thresholds)
    with pytest.raises(ValueError, match="unresolved external"):
        map_evidence_ids(result, ())
    remapped = tuple(replace(v, value_id=f"v_{v.name}_{i + 200:04d}") for i, v in enumerate(result.values))
    mapping = map_evidence_ids(result, remapped)
    assert mapping and all(a != b for a, b in mapping.items())
    with pytest.raises(ValueError, match="ambiguous"):
        map_evidence_ids(result, (*remapped, remapped[0]))


def test_thresholds_are_loaded_and_not_duplicated_for_decisions(d12_rows, d12_exercises, thresholds):
    modified = thaw_json(thresholds)
    modified["hypotheses"]["volume_supported_below"] = 2
    result = annotate(d12_rows(), d12_exercises, modified)
    assert levels(result, "insufficient_weekly_volume") == [(None, "chest", "weak")]


def test_empty_hypotheses_with_none_and_partial_are_valid(d12_rows, d12_exercises, thresholds):
    # High enough weekly volume, rising e1RM, flat drift, stable frequency and
    # load below the spike band. Nothing should be asserted merely to fill a list.
    rows = tuple(replace(r, weight_kg=100 + (35 - (d12_rows()[-1].at - r.at).days) / 7)
                 for r in d12_rows(sets=8))
    result = annotate(rows, d12_exercises, thresholds)
    assert result.analysis.hypotheses == () and result.analysis.abstention.abstain == "none"
    without_rpe = annotate(tuple(replace(r, rpe=None) for r in rows), d12_exercises, thresholds)
    assert without_rpe.analysis.hypotheses == () and without_rpe.analysis.abstention.abstain == "partial"


def test_partial_history_and_coverage_reasons_preserve_spec_order(d12_rows, d12_exercises, thresholds):
    result = annotate(d12_rows((14, 7, 0), rpe=None), d12_exercises, thresholds)
    assert result.analysis.abstention.abstain == "partial"
    assert [r.split()[0] for r in result.analysis.abstention.reasons] == ["History", "Maximum", "RPE"]
    assert "load_spike" not in {h.hypothesis_label for h in result.analysis.hypotheses}


def test_older_positive_note_survives_separate_negated_correction(d12_rows, d12_exercises, thresholds):
    as_of = d12_rows()[-1].at.date()
    negated = AssessedNote("public-negated", "PUBLIC SYNTHETIC TEST ONLY: no travel", as_of, PRESS)
    positive = AssessedNote("public-positive", "PUBLIC SYNTHETIC TEST ONLY: travel", as_of - timedelta(days=20), PRESS)
    correction = HumanCorrection(negated.note_id, "negated_confounder", "PUBLIC SYNTHETIC REVIEW FIXTURE", "2031-01-01", "Synthetic correction")
    result = annotate(d12_rows(), d12_exercises, thresholds, notes=(negated, positive), corrections=(correction,))
    assert levels(result, "confounder_present") == [(None, None, "weak")]
