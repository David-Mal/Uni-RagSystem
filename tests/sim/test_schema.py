"""D12 schema invariants; synthetic records are not empirical label evidence."""

from dataclasses import replace

import pytest
from src.schemas.enums import TriageLevel

from src.sim.schema import Abstention, AnalysisResult, EvidenceValue, ExpectedHypothesis, GroundTruth, HYPOTHESIS_LABELS


def hypothesis(label="load_spike", level="weak"):
    scope = {"exercise_id": "Public_Lift"} if label in HYPOTHESIS_LABELS[1:3] else {"muscle": "chest"} if label == HYPOTHESIS_LABELS[0] else {}
    return ExpectedHypothesis(label, level, **scope)


@pytest.mark.parametrize("label", HYPOTHESIS_LABELS)
@pytest.mark.parametrize("level", ("supported", "weak", "insufficient"))
def test_closed_vocabulary_and_permitted_insufficient_levels(label, level):
    if level == "insufficient" and label not in HYPOTHESIS_LABELS[:3]:
        with pytest.raises(ValueError, match="never assigns"):
            hypothesis(label, level)
    else:
        assert hypothesis(label, level).hypothesis_label == label


@pytest.mark.parametrize("label", ("abstain", "injury_prediction", ""))
def test_reject_non_hypothesis_labels(label):
    with pytest.raises(ValueError):
        ExpectedHypothesis(label, "supported")


@pytest.mark.parametrize("gate", ("green", "yellow", "red", "unreadable"))
def test_gate_separation_and_round_trip(annotation, gate):
    original = annotation(gate_outcome=gate, **({"analysis": None} if gate in ("red", "unreadable") else {}))
    assert GroundTruth.from_json_bytes(original.to_json_bytes()) == original
    if gate != "unreadable":
        assert isinstance(original.gate_outcome, TriageLevel)
    assert original.to_json_bytes().endswith(b"\n") and b"\r" not in original.to_json_bytes()
    with pytest.raises(ValueError, match="analysis result"):
        replace(original, analysis=AnalysisResult((), Abstention("none")) if original.analysis is None else None)


@pytest.mark.parametrize("changes", (
    {"has_numeric_trap": 1}, {"cluster_id": " "}, {"scenario_id": ""}, {"gate_outcome": "allow"}, {"seed": True},
    {"injected_parameters": {"x": float("nan")}}, {"injected_parameters": {1: "bad"}},
    {"injected_parameters": {"x": object()}},
))
def test_reject_invalid_annotation(annotation, changes):
    with pytest.raises(ValueError):
        annotation(**changes)


@pytest.mark.parametrize("kind,reasons", ((True, ()), ("none", ("reason",)), ("partial", ()), ("full", ()),
                                        ("partial", ("",)), ("partial", ("r", "r"))))
def test_abstention_modes_are_strict(kind, reasons):
    with pytest.raises(ValueError):
        Abstention(kind, reasons)


def test_unique_scoped_keys_and_order():
    a = ExpectedHypothesis("stagnant_load_progression", "insufficient", "Public_A")
    b = replace(a, exercise_id="Public_B")
    assert len(AnalysisResult((a, b), Abstention("partial", ("synthetic",))).hypotheses) == 2
    for entries in ((a, a), (b, a)):
        with pytest.raises(ValueError):
            AnalysisResult(entries, Abstention("none"))
    with pytest.raises(ValueError, match="empty hypothesis"):
        AnalysisResult((a,), Abstention("full", ("synthetic",)))


@pytest.mark.parametrize("label,exercise,muscle", (
    ("load_spike", "Public_A", None), ("fatigue_accumulation", None, None),
    ("stagnant_load_progression", "unknown", None), ("insufficient_weekly_volume", None, None),
    ("logging_quality_issue", None, "chest"), ("insufficient_weekly_volume", None, "invented muscle"),
))
def test_scope_contract(label, exercise, muscle):
    with pytest.raises(ValueError):
        ExpectedHypothesis(label, "supported", exercise, muscle)


def test_actual_evidence_references_must_exist_and_match_scope(annotation):
    values = (EvidenceValue("v_e1rm_slope_0001", "e1rm_slope", 0, "Public_A"),
              EvidenceValue("v_e1rm_sessions_0002", "e1rm_sessions", 6, "Public_A"))
    entry = ExpectedHypothesis("stagnant_load_progression", "supported", "Public_A", value_ids=tuple(v.value_id for v in values))
    result = AnalysisResult((entry,), Abstention("none"))
    valid = annotation(analysis=result, values=values)
    assert GroundTruth.from_json_bytes(valid.to_json_bytes()) == valid
    for invalid_values in ((), values[:1], (values[0], values[0]), (replace(values[0], exercise_id="Public_B"), values[1])):
        with pytest.raises(ValueError):
            replace(valid, values=invalid_values)
    with pytest.raises(ValueError):
        replace(valid, analysis=AnalysisResult((replace(entry, value_ids=entry.value_ids[::-1]),), Abstention("none")))


def test_json_rejects_legacy_unknown_and_malformed_fields(annotation):
    for field, value in (("abstain", False), ("expected_hypotheses", []), ("unexpected", True)):
        data = annotation().to_dict()
        data[field] = value
        with pytest.raises(ValueError):
            GroundTruth.from_dict(data)
    for raw in (b"not JSON", b"[]", b"{}"):
        with pytest.raises(ValueError):
            GroundTruth.from_json_bytes(raw)
    data = annotation().to_dict()
    data["analysis"]["abstention"]["reasons"] = "not an array"
    with pytest.raises(ValueError):
        GroundTruth.from_dict(data)


def test_parameter_and_provenance_snapshots_are_deeply_immutable(annotation):
    injected = {"nested": {"items": [{"value": 4}]}}
    provenance = {"source": ["public synthetic schema test"]}
    item = annotation(injected_parameters=injected, provenance=provenance)
    encoded = item.to_json_bytes()
    injected["nested"]["items"][0]["value"] = 8
    provenance["source"].append("changed")
    with pytest.raises(TypeError):
        item.injected_parameters["nested"]["items"][0]["value"] = 5
    with pytest.raises(AttributeError):
        item.provenance["source"].append("changed")
    assert item.to_json_bytes() == encoded
    assert GroundTruth.from_json_bytes(encoded) == item
