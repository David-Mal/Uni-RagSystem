"""Offline contract tests for the predefined-plan controller (issue #120)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from src.gate.gate import AgentContext, assess
from src.gate.signals import GateSignals
from src.ingest import CanonicalSet, CanonicalSets, open_store
from src.mcp_server.schemas import ToolErrorOutput
from src.orchestrator.controller_b_prime import BPrimeResult, PlanEvidence, make_plan_selector, run_controller_b_prime
from src.schemas.enums import EvidenceLevel, HypothesisLabel
from src.schemas.models import Claim
from src.tools.common import Provenance, ToolError, Value, ValueIdFactory
from src.tools.e1rm import E1rmResult
from src.tools.load import LoadResult
from src.tools.sufficiency import AnalysisName, SufficiencyResult
from src.tools.weekly_sets import WeeklySetsResult
from src.training import run_baseline

BENCH = "Barbell_Bench_Press_-_Medium_Grip"
SQUAT = "Barbell_Squat"
SCOPE = (BENCH, SQUAT)
CHECK = "check_data_sufficiency"
VOLUME = "weekly_sets_per_muscle"
STRENGTH = "compute_e1rm_and_drift"
LOAD = "uncoupled_load_analyzer"


@pytest.fixture
def context() -> AgentContext:
    rows = tuple(
        CanonicalSet.build(
            workout_ts=datetime(2026, 11, 2),
            exercise_name_raw=exercise_id,
            exercise_id=exercise_id,
            set_index=1,
            weight_kg=50.0,
            source_unit="kg",
            reps=5,
            source_app="fixture",
        )
        for exercise_id in SCOPE
    )
    with open_store() as store:
        store.append_sets("fixture", CanonicalSets(sets=rows))
        return AgentContext(assess([], None, store, GateSignals(), log_id="fixture"))


def sufficiency(
    *,
    analyses: tuple[AnalysisName, ...] = ("weekly_volume", "e1rm_trend", "rpe_drift", "load_ratio"),
    eligible: tuple[str, ...] = SCOPE,
    reasons: tuple[str, ...] = (),
) -> SufficiencyResult:
    return SufficiencyResult(
        sufficient=bool(analyses),
        partial_abstention=bool(analyses and reasons),
        allowed_analyses=list(analyses),
        eligible_exercise_ids=list(eligible),
        reasons=list(reasons),
    )


def choice(plan: str, exercise_ids: tuple[str, ...] = SCOPE) -> str:
    return json.dumps({"plan": plan, "exercise_ids": exercise_ids})


@dataclass
class Script:
    selection: str
    checks: list[SufficiencyResult | ToolErrorOutput] = field(default_factory=lambda: [sufficiency()])
    errors: dict[str, ToolErrorOutput] = field(default_factory=dict)
    drift_error: ToolError | None = None
    with_drift: bool = False
    calls: list[tuple[str, tuple[str, ...], str | None]] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    schemas: list[dict[str, Any]] = field(default_factory=list)
    evaluated: list[PlanEvidence] = field(default_factory=list)
    ids: ValueIdFactory = field(default_factory=ValueIdFactory)

    def choose(self, prompt: str, schema: dict[str, Any]) -> str:
        self.prompts.append(prompt)
        self.schemas.append(schema)
        return self.selection

    async def dispatch(
        self, name: str, exercise_ids: tuple[str, ...], exercise_id: str | None = None
    ) -> dict[str, Any]:
        self.calls.append((name, exercise_ids, exercise_id))
        if name == CHECK:
            return self.checks.pop(0).model_dump(mode="json")
        if name in self.errors:
            return self.errors[name].model_dump(mode="json")

        # Two fixture sets of five reps give 5 + 5 = 10. Only the evidence handoff is under test.
        value = Value(
            value_id=self.ids.new("fixture_reps"),
            name="fixture_reps",
            value=10,
            unit="reps",
            provenance=Provenance(
                formula="5 + 5", input_row_ids=["one", "two"], tool_version=name, config_hash="fixture"
            ),
        )
        if name == VOLUME:
            result = WeeklySetsResult(values=[value])
        elif name == STRENGTH:
            assert exercise_id is not None
            drift_values: list[Value] = []
            if self.with_drift:
                # Four weekly sessions at 50 kg have RPEs 7, 8, 9, 10, or one RPE point per week.
                drift_values = [
                    Value(
                        value_id=self.ids.new(metric),
                        name=metric,
                        value=number,
                        unit=unit,
                        provenance=Provenance(
                            formula=formula, input_row_ids=["one", "two", "three", "four"],
                            tool_version=name, config_hash="fixture",
                        ),
                    )
                    for metric, number, unit, formula in (
                        ("rpe_drift_slope", 1, "rpe/week", "(10 - 7) / 3"),
                        ("drift_reference_load", 50, "kg", "mode(50, 50, 50, 50)"),
                        ("drift_sessions", 4, "sessions", "1 + 1 + 1 + 1"),
                    )
                ]
            result = E1rmResult(
                tool_version=STRENGTH,
                values=[value, *drift_values],
                summary={"rpe_drift": {"trend": "up"}} if drift_values else {},
                exercise_id=exercise_id,
                sessions=[],
                sessions_used=4,
                trend="flat",
                drift_trend="up" if drift_values else None,
                drift_error=self.drift_error,
            )
        else:
            assert name == LOAD
            result = LoadResult(tool_version=LOAD, values=[value])
        return result.model_dump(mode="json")

    def evaluate(self, context: AgentContext, evidence: PlanEvidence) -> tuple[Claim, ...]:
        assert context.log_id == "fixture"
        self.evaluated.append(evidence)
        value = next(value for step in evidence.analyses for value in getattr(step.result, "values", ()))
        return (
            Claim(
                hypothesis_label=HypothesisLabel.LOGGING_QUALITY_ISSUE,
                evidence_level=EvidenceLevel.WEAK,
                numbers=[value.value_id],
                text="Scripted test claim.",
            ),
        )

    def run(self, context: AgentContext) -> BPrimeResult:
        return asyncio.run(
            run_controller_b_prime(
                context, choose_plan=self.choose, dispatch=self.dispatch, evaluate_claims=self.evaluate
            )
        )


@pytest.mark.parametrize(
    ("plan", "tools"),
    [
        ("volume", [VOLUME]),
        ("strength_trend", [STRENGTH, STRENGTH]),
        ("load", [LOAD]),
        ("full", [VOLUME, STRENGTH, STRENGTH, LOAD]),
    ],
)
def test_each_configured_plan_dispatches_in_order(
    context: AgentContext, plan: str, tools: list[str]
) -> None:
    script = Script(choice(plan, exercise_ids=tuple(reversed(SCOPE))))

    result = script.run(context)

    assert [name for name, _, _ in script.calls] == [CHECK, *tools]
    assert all(scope == SCOPE for _, scope, _ in script.calls)
    assert result.plan == plan
    assert result.exercise_ids == SCOPE
    assert result.stop_reason == "finished"
    assert result.abstention == "none"
    assert not result.used_fallback
    assert result.evidence is not None
    assert script.evaluated == [result.evidence]
    assert result.claims[0].numbers == ["v_fixture_reps_0001"]
    assert result.evidence.analyses[0].result.values[0].provenance.input_row_ids == ["one", "two"]


def test_selector_schema_exposes_only_configured_plans_and_gate_approved_exercises(context: AgentContext) -> None:
    script = Script(choice("volume"))
    script.run(context)

    schema, = script.schemas
    validator = Draft202012Validator(schema)
    assert set(schema["properties"]) == {"plan", "exercise_ids"}
    assert set(schema["properties"]["plan"]["enum"]) == {"volume", "strength_trend", "load", "full"}
    assert set(schema["properties"]["exercise_ids"]["items"]["enum"]) == set(SCOPE)
    assert validator.is_valid(json.loads(script.selection))
    assert not validator.is_valid({"plan": "volume", "exercise_ids": [BENCH], "log_id": "forged"})
    assert not validator.is_valid({"plan": "volume", "exercise_ids": ["Machine_Row"]})


def test_loaded_model_adapter_passes_schema_to_the_constrained_generator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tokenizer, model = object(), object()
    schema = {"type": "object"}

    def generator(tok: object, loaded: object, grammar: dict[str, Any], max_new_tokens: int):
        assert (tok, loaded, grammar, max_new_tokens) == (tokenizer, model, schema, 100)

        def generate(prompt: str) -> str:
            assert prompt == "chat: choose a plan"
            return choice("volume")

        return generate

    monkeypatch.setattr(run_baseline, "Generator", generator)
    monkeypatch.setattr(run_baseline, "chat_prompt", lambda tok, prompt: f"chat: {prompt}")

    select = make_plan_selector(tokenizer, model, max_new_tokens=100)

    assert select("choose a plan", schema) == choice("volume")


def test_controller_requires_a_real_gate_context() -> None:
    script = Script(choice("volume"))

    with pytest.raises(TypeError, match="requires a gated AgentContext"):
        script.run(object())

    assert not script.calls
    assert not script.prompts


@pytest.mark.parametrize("selection", [choice("unknown-plan"), "invalid json"])
def test_invalid_plan_choice_falls_back_to_full(context: AgentContext, selection: str) -> None:
    script = Script(selection)

    result = script.run(context)

    assert result.plan == "full"
    assert result.used_fallback
    assert [name for name, _, _ in script.calls] == [CHECK, VOLUME, STRENGTH, STRENGTH, LOAD]


def test_out_of_scope_exercise_is_refused_even_when_plan_is_invalid(context: AgentContext) -> None:
    script = Script(choice("unknown-plan", (BENCH, "Machine_Row")))

    result = script.run(context)

    assert script.calls == [(CHECK, SCOPE, None)]
    assert result.stop_reason == "invalid_exercise"
    assert not result.used_fallback
    assert not result.claims
    assert not script.evaluated


def test_selected_subset_is_rechecked_before_executing_plan(context: AgentContext) -> None:
    reason = "The selected exercise has too few sessions for a trend."
    script = Script(
        choice("full", (SQUAT,)),
        checks=[
            sufficiency(eligible=(BENCH,)),
            sufficiency(analyses=("weekly_volume",), eligible=(), reasons=(reason,)),
        ],
    )

    result = script.run(context)

    assert script.calls == [(CHECK, SCOPE, None), (CHECK, (SQUAT,), None), (VOLUME, (SQUAT,), None)]
    assert result.abstention == "partial"
    assert reason in result.reasons
    assert result.evidence is not None
    assert result.evidence.exercise_ids == (SQUAT,)
    assert result.evidence.sufficiency.allowed_analyses == ["weekly_volume"]


def test_strength_uses_only_trend_eligible_exercises_and_keeps_good_evidence(context: AgentContext) -> None:
    drift_error = ToolError(code="rpe_missing", message="No comparable load with RPE.")
    script = Script(
        choice("strength_trend"),
        checks=[sufficiency(eligible=(BENCH,))],
        drift_error=drift_error,
    )

    result = script.run(context)

    assert script.calls == [(CHECK, SCOPE, None), (STRENGTH, SCOPE, BENCH)]
    assert result.evidence is not None
    trend, = result.evidence.analyses
    assert trend.analyses == frozenset({"e1rm_trend"})
    assert result.claims[0].numbers == ["v_fixture_reps_0001"]
    assert result.abstention == "partial"
    assert any(SQUAT in reason for reason in result.reasons)


def test_strength_evidence_discards_drift_when_only_e1rm_is_allowed(context: AgentContext) -> None:
    script = Script(
        choice("strength_trend"),
        checks=[sufficiency(analyses=("e1rm_trend",), eligible=(BENCH,))],
        with_drift=True,
    )

    result = script.run(context)

    assert result.evidence is not None
    trend, = result.evidence.analyses
    assert trend.analyses == frozenset({"e1rm_trend"})
    assert isinstance(trend.result, E1rmResult)
    assert [value.name for value in trend.result.values] == ["fixture_reps"]
    assert trend.result.drift_trend is None
    assert "rpe_drift" not in trend.result.summary
    assert script.evaluated == [result.evidence]


def test_full_abstention_stops_before_plan_selection_or_evaluation(context: AgentContext) -> None:
    reason = "No eligible analyses."
    script = Script(choice("full"), checks=[sufficiency(analyses=(), eligible=(), reasons=(reason,))])

    result = script.run(context)

    assert script.calls == [(CHECK, SCOPE, None)]
    assert not script.prompts
    assert not script.evaluated
    assert result.abstention == "full"
    assert result.stop_reason == "abstained"
    assert result.reasons == (reason,)


def test_sufficiency_error_stops_before_plan_selection_or_evaluation(context: AgentContext) -> None:
    failure = ToolErrorOutput(code="unknown_log", message="Fixture store was lost.", tool_version=CHECK)
    script = Script(choice("full"), checks=[failure])

    result = script.run(context)

    assert script.calls == [(CHECK, SCOPE, None)]
    assert not script.prompts
    assert not script.evaluated
    assert result.stop_reason == "tool_error"
    assert not result.claims


def test_analysis_tool_error_is_recorded_without_evaluating_claims(context: AgentContext) -> None:
    failure = ToolErrorOutput(code="no_rows", message="No sets were available.", tool_version=LOAD)
    script = Script(choice("load"), errors={LOAD: failure})

    result = script.run(context)

    assert script.calls == [(CHECK, SCOPE, None), (LOAD, SCOPE, None)]
    assert not script.evaluated
    assert result.stop_reason == "tool_error"
    assert result.evidence is not None
    outcome, = result.evidence.analyses
    assert outcome.result == failure
