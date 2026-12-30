"""D12 shape tests only; explicit public fixture values are not golden evidence."""

import pytest

from src.annotations.d12 import LABELS, validate_analysis, validate_gate_result
from src.tier1.schema import SourceDeclaration, plan_inventory

EXERCISE = "Barbell_Bench_Press_-_Medium_Grip"


def hypothesis(label, level="supported", **changes):
    value = {"hypothesis_label": label, "evidence_level": level,
             "exercise_id": EXERCISE if label in LABELS[1:3] else None,
             "muscle": "chest" if label == LABELS[0] else None, "value_ids": []}
    return {**value, **changes}


def analysis(hypotheses=(), state="none", reasons=()):
    return {"hypotheses": list(hypotheses), "abstention": {"abstain": state, "reasons": list(reasons)}}


def evidence(name, number, eid=None, muscle=None):
    return {"value_id": f"v_{name}_{number:04d}", "name": name, "value": 0,
            "exercise_id": eid, "muscle": muscle, "unit": None}


@pytest.mark.parametrize("label", LABELS)
@pytest.mark.parametrize("level", ("supported", "weak", "insufficient"))
def test_closed_levels_and_scopes(label, level):
    record = hypothesis(label, level)
    names = {LABELS[0]: ("weekly_sets_mean_chest",), LABELS[1]: ("rpe_drift_slope", "e1rm_slope"),
             LABELS[2]: ("e1rm_slope", "e1rm_sessions"), LABELS[3]: ("acute_chronic_ratio", "acute_load", "chronic_load_weekly"),
             LABELS[4]: ("largest_gap_days",), LABELS[5]: () if level == "supported" else ("rpe_logged_sets", "window_working_sets"), LABELS[6]: ()}[label]
    values = [evidence(name, i + 42, record["exercise_id"], record["muscle"]) for i, name in enumerate(names)]
    record["value_ids"] = [v["value_id"] for v in values]
    if level == "insufficient" and label not in LABELS[:3]:
        with pytest.raises(ValueError):
            validate_analysis(analysis([record]), values, {EXERCISE})
    else:
        validate_analysis(analysis([record]), values, {EXERCISE})


def test_actual_subset_inventory_does_not_invent_producer_counter():
    values = [evidence("e1rm_slope", 42, EXERCISE), evidence("e1rm_sessions", 99, EXERCISE)]
    record = hypothesis(LABELS[2], value_ids=[v["value_id"] for v in values])
    validate_analysis(analysis([record]), values, {EXERCISE})
    for bad_values in ([], values[:1], values + [values[0]], [{**values[0], "exercise_id": None}, values[1]]):
        with pytest.raises(ValueError):
            validate_analysis(analysis([record]), bad_values, {EXERCISE})
    with pytest.raises(ValueError):
        validate_analysis(analysis([record]), [{**values[0], "value_id": "v_e1rm_slope_extra_0042"}, values[1]], {EXERCISE})


@pytest.mark.parametrize("bad", (float("nan"), float("inf"), float("-inf"), True, "1"))
def test_invalid_numeric_evidence_is_not_certified(bad):
    value = evidence("weekly_sets_mean_chest", 42, muscle="chest")
    value["value"] = bad
    record = hypothesis(LABELS[0], value_ids=[value["value_id"]])
    with pytest.raises(ValueError, match="finite numeric"):
        validate_analysis(analysis([record]), [value], {EXERCISE})


@pytest.mark.parametrize("gate", ("red", "unreadable"))
def test_gate_outcomes_separate_from_analysis(gate):
    validate_gate_result(gate, None, [], [], {EXERCISE})
    with pytest.raises(ValueError):
        validate_gate_result(gate, analysis(), [], [], {EXERCISE})


@pytest.mark.parametrize("state,reasons", (("full", ("PUBLIC REASON",)), ("partial", ("PUBLIC REASON",)), ("none", ())))
def test_abstention_modes(state, reasons):
    validate_analysis(analysis(state=state, reasons=reasons), [], {EXERCISE})
    if state == "full":
        with pytest.raises(ValueError):
            validate_analysis(analysis([hypothesis(LABELS[6])], state, reasons), [], {EXERCISE})


def test_order_duplicate_keys_and_invalid_scope():
    a = hypothesis(LABELS[0], "insufficient")
    b = hypothesis(LABELS[2], "insufficient")
    validate_analysis(analysis([a, b]), [], {EXERCISE})
    for records in ([a, a], [b, a], [{**b, "exercise_id": "unknown"}], [{**a, "muscle": None}], [{**b, "exercise_id": None}]):
        with pytest.raises(ValueError):
            validate_analysis(analysis(records), [], {EXERCISE})


def test_ordered_reason_metadata_and_rpe_check_dependency():
    payload = analysis(state="partial", reasons=("PUBLIC HISTORY", "PUBLIC RPE"))
    validate_gate_result("green", payload, [], ["history", "rpe_coverage"], {EXERCISE})
    for codes in (["rpe_coverage", "history"], ["history"], ["rpe_coverage", "comparable_load"]):
        with pytest.raises(ValueError):
            validate_gate_result("green", payload, [], codes, {EXERCISE})


def test_human_envelope_preserves_pending_eligibility(source_factory, label_factory):
    source = source_factory()
    record = hypothesis(LABELS[2], "insufficient")
    label = label_factory(source, "0" * 64, analysis=analysis([record]))
    label.validate_structure(public_fixture=True)
    assert label.eligibility_pending
    with pytest.raises(ValueError):
        label.validate_structure(public_fixture=False)
    yellow = label.model_copy(update={"gate_outcome": "yellow", "allowed_exercise_ids": ()})
    with pytest.raises(ValueError):
        yellow.validate_structure(public_fixture=True)


def test_source_lifter_registry_and_inventory_validation(source_factory):
    source = source_factory()
    plan = {"scenario_id": "public-1", "source_log_id": source.source_log_id, "cluster_id": source.cluster_id,
            "intended_hypotheses": [], "intended_abstention": True, "confounders": [], "numeric_traps": [],
            "documented_edits": [], "author": "PUBLIC_FIXTURE_AUTHOR", "preparation_status": "planned",
            "annotation_status": "pending", "review_status": "pending", "prepared_directory": None}
    assert len(plan_inventory([plan], [source], complete=False)) == 1
    for field in ("confounders", "numeric_traps"):
        with pytest.raises(ValueError):
            plan_inventory([{**plan, field: ["other"]}], [source], complete=False)
    for bad_rows in ([plan, plan], [{**plan, "cluster_id": "artificial-case-cluster"}], [plan]):
        with pytest.raises(ValueError):
            plan_inventory(bad_rows, [source], complete=bad_rows == [plan])
    second = SourceDeclaration.model_validate({**source.to_dict(), "source_log_id": "other-export-name", "cluster_id": "fake-independent-lifter"})
    with pytest.raises(ValueError):
        plan_inventory([plan], [source, second], complete=False)


@pytest.mark.parametrize("field,category", [
    ("confounders", "stress"), ("confounders", "sleep loss"), ("numeric_traps", "bodyweight_zero_load"),
    ("numeric_traps", "implausible_weight"), ("numeric_traps", "missing_rpe"), ("numeric_traps", "travel"),
])
def test_unsupported_coverage_categories_rejected(field, category):
    from src.tier1.schema import Coverage
    with pytest.raises(ValueError):
        Coverage.model_validate({"confounders": [], "numeric_traps": [], "rationale": "PUBLIC", field: [category]})


def test_no_mandatory_per_hypothesis_or_category_quotas_invented():
    from src.tier1.workflow import require_minima
    report = {"scenarios": 60, "annotated_abstentions": 20,
              "human_reported_confounder_categories": {"sleep_loss": 1}, "human_reported_numeric_trap_categories": {"failed_reps": 1}}
    require_minima(report)
    for field in ("scenarios", "annotated_abstentions"):
        with pytest.raises(ValueError):
            require_minima({**report, field: report[field] - 1})
    for field in ("human_reported_confounder_categories", "human_reported_numeric_trap_categories"):
        with pytest.raises(ValueError):
            require_minima({**report, field: {}})
