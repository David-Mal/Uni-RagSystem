from dataclasses import replace

import pytest

from src.sim.annotations import derive_annotations, AnnotationContext
from src.sim.quotas import QuotaError, QuotaRequirements, count_quotas, validate_quotas
from src.sim.schema import Abstention, AnalysisResult, ExpectedHypothesis


def test_full_issue_quota_arithmetic_uses_computed_annotations(d12_rows, d12_exercises, thresholds):
    rows = tuple(replace(r, rpe=None) for r in d12_rows())
    records = [derive_annotations(rows, d12_exercises, thresholds, AnnotationContext("green"),
                                 scenario_id=f"public-{i}", cluster_id="public", seed=i, injected_parameters={}) for i in range(150)]
    counts = count_quotas(records)
    assert counts.total == 150 and counts.abstention == 150
    assert counts.by_hypothesis["insufficient_weekly_volume"] == 150
    assert counts.by_hypothesis["load_spike"] == counts.confounders == counts.numeric_traps == 0
    with pytest.raises(QuotaError) as caught:
        validate_quotas(records)
    assert caught.value.shortfalls["load_spike"] == 20
    assert "insufficient_weekly_volume" not in caught.value.shortfalls


def test_multiple_muscles_and_exercises_count_once_per_scenario(annotation):
    entries = tuple(ExpectedHypothesis("insufficient_weekly_volume", "insufficient", muscle=m) for m in ("chest", "triceps"))
    item = annotation(analysis=AnalysisResult(entries, Abstention("partial", ("synthetic schema arithmetic only",))))
    counts = count_quotas([item])
    assert counts.by_hypothesis["insufficient_weekly_volume"] == 1 and counts.total == 1
    assert counts.abstention == 1


def test_gate_blocks_are_not_analysis_abstention_or_confounder_quota(annotation):
    record = annotation(gate_outcome="red", analysis=None, has_confounder=True)
    counts = count_quotas([record])
    assert counts.abstention == counts.confounders == 0
    assert all(value == 0 for value in counts.by_hypothesis.values())


def test_shortfalls_report_exact_missing_counts():
    with pytest.raises(QuotaError) as caught:
        validate_quotas([])
    assert caught.value.shortfalls["total"] == 150
    assert caught.value.shortfalls["abstention"] == 30


def test_duplicate_items_do_not_inflate_counts(annotation):
    item = annotation()
    with pytest.raises(ValueError, match="duplicate"):
        count_quotas([item, item])


@pytest.mark.parametrize("value", (-1, True, 1.5))
def test_reject_invalid_quota(value):
    with pytest.raises(ValueError):
        QuotaRequirements(total=value)
