"""Offline tests for Controller B's action and evidence boundaries."""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from src.gate.gate import AgentContext, assess
from src.gate.signals import GateSignals
from src.ingest import CanonicalSet, CanonicalSets, open_store
from src.mcp_server.schemas import TOOL_INPUT_MODELS
from src.orchestrator import controller_b
from src.orchestrator.answer import INSUFFICIENT_TEXT, render_claims
from src.orchestrator.controller_b import ControllerBResult, make_action_selector, run_controller_b
from src.orchestrator.controller_b_actions import build_action_schema, decoding_schema
from src.orchestrator.run import analyze
from src.schemas.enums import EvidenceLevel, HypothesisLabel
from src.schemas.models import Claim
from src.tools.common import Provenance, Value
from src.tools.load import LoadResult
from src.tools.retrieve_knowledge import KnowledgeChunk, KnowledgeResult
from src.tools.sufficiency import SufficiencyResult
from src.tools.weekly_sets import WeeklySetsResult
from src.training import run_baseline
from tests.orchestrator.helpers import BENCH as BENCH_NAME, sessions

BENCH = "Barbell_Bench_Press_-_Medium_Grip"
SQUAT = "Barbell_Squat"
CHECK = "check_data_sufficiency"
VOLUME = "weekly_sets_per_muscle"
STRENGTH = "compute_e1rm_and_drift"
LOAD = "uncoupled_load_analyzer"
KNOWLEDGE = "retrieve_knowledge"
VALUE_ID = "v_weekly_effective_sets_0001"
CHUNK_ID = "syn01#c00"
TOOL_SCHEMAS = {name: model.model_json_schema() for name, model in TOOL_INPUT_MODELS.items()}


@pytest.fixture
def context() -> AgentContext:
    rows = tuple(
        CanonicalSet.build(
            workout_ts=datetime(2026, 11, 2),
            exercise_name_raw="Barbell Bench Press",
            exercise_id=BENCH,
            set_index=index,
            weight_kg=50,
            source_unit="kg",
            reps=5,
            rpe=8,
            source_app="fixture",
        )
        for index in (1, 2)
    )
    with open_store() as store:
        store.append_sets("fixture", CanonicalSets(sets=rows))
        return AgentContext(assess([], None, store, GateSignals(), log_id="fixture"))


def _responses() -> dict[str, dict[str, Any]]:
    # Each non-warmup set at RPE 8 contributes one primary-muscle set. 1 + 1 = 2.
    value = Value(
        value_id=VALUE_ID,
        name="weekly_effective_sets",
        value=2,
        unit="sets",
        provenance=Provenance(
            formula="1 + 1",
            input_row_ids=["one", "two"],
            tool_version="weekly_sets_per_muscle-1.0.0",
            config_hash="fixture",
        ),
    )
    return {
        CHECK: SufficiencyResult(
            sufficient=True, allowed_analyses=["weekly_volume"], eligible_exercise_ids=[]
        ).model_dump(mode="json"),
        VOLUME: WeeklySetsResult(
            values=[value], summary={"effective_sets": {"value_id": VALUE_ID, "value": 2, "unit": "sets"}}
        ).model_dump(mode="json"),
        KNOWLEDGE: KnowledgeResult(
            chunks=[KnowledgeChunk(chunk_id=CHUNK_ID, text="Training volume background.", citation_keys=["fixture"])]
        ).model_dump(mode="json"),
    }


def _call(action: str, **arguments: Any) -> dict[str, Any]:
    return {"action": action, "arguments": arguments}


def _finish(*, value_id: str = VALUE_ID, chunk_id: str | None = None) -> dict[str, Any]:
    claim = Claim(
        hypothesis_label=HypothesisLabel.INSUFFICIENT_WEEKLY_VOLUME,
        evidence_level=EvidenceLevel.SUPPORTED,
        exercise_id=BENCH,
        numbers=[value_id],
        citations=[] if chunk_id is None else [chunk_id],
        text="The log shows 2 effective sets.",
    )
    return {"action": "finish", "claims": [claim.model_dump(mode="json")]}


@dataclass
class _Script:
    actions: list[dict[str, Any]]
    responses: dict[str, dict[str, Any]] = field(default_factory=_responses)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    schemas: list[dict[str, Any]] = field(default_factory=list)

    async def select(self, prompt: str, schema: dict[str, Any]) -> str:
        self.prompts.append(prompt)
        self.schemas.append(schema)
        return json.dumps(self.actions.pop(0))

    async def dispatch(self, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((action, arguments))
        return self.responses[action]

    def run(self, context: AgentContext, config_path: Path | None = None) -> ControllerBResult:
        return asyncio.run(
            run_controller_b(
                context,
                tool_schemas=TOOL_SCHEMAS,
                select_action=self.select,
                dispatch=self.dispatch,
                config_path=config_path,
            )
        )


def _config(tmp_path: Path, *, max_steps: int = 8, timeout_seconds: float = 5.0) -> Path:
    path = tmp_path / "controller-b.yaml"
    path.write_text(
        f"max_steps: {max_steps}\ntimeout_seconds: {timeout_seconds}\nmax_new_tokens: 32\n",
        encoding="utf-8",
    )
    return path


def test_model_can_choose_tools_and_finish_with_run_local_evidence(context: AgentContext) -> None:
    script = _Script([_call(CHECK), _call(VOLUME), _call(KNOWLEDGE, query="Weekly sets"), _finish(chunk_id=CHUNK_ID)])

    result = script.run(context)

    assert [action for action, _ in script.calls] == [CHECK, VOLUME, KNOWLEDGE]
    assert result.stop_reason == "finished"
    assert result.abstention == "none"
    assert result.claims == (Claim.model_validate(_finish(chunk_id=CHUNK_ID)["claims"][0]),)
    assert result.values[VALUE_ID].provenance.input_row_ids == ["one", "two"]
    assert result.chunks[CHUNK_ID].citation_keys == ["fixture"]
    assert VALUE_ID in script.prompts[-1]
    assert CHUNK_ID in script.prompts[-1]
    assert any(step.dispatched and step.value_ids == (VALUE_ID,) for step in result.trace)
    assert any(step.dispatched and step.chunk_ids == (CHUNK_ID,) for step in result.trace)


def test_generated_claim_puts_quantities_only_in_references(context: AgentContext) -> None:
    schema = build_action_schema(
        TOOL_SCHEMAS, allowed_exercise_ids=context.allowed_exercise_ids, allowed_hypotheses=context.allowed_hypotheses,
    )
    constrained = Draft202012Validator(decoding_schema(schema, [VALUE_ID], []))
    claim = _finish()
    assert Draft202012Validator(schema).is_valid(claim)
    assert not constrained.is_valid(claim)
    claim["claims"][0]["text"] = "The E₁RM trend is flat."
    assert not constrained.is_valid(claim)
    claim["claims"][0]["text"] = "Weekly training volume is low."
    assert constrained.is_valid(claim)
    claim["claims"][0]["numbers"] = ["v_unknown_0001"]
    assert not constrained.is_valid(claim)
    claim["claims"][0]["numbers"] = [VALUE_ID]
    claim["claims"][0]["citations"] = [CHUNK_ID]
    assert not constrained.is_valid(claim)
    assert Draft202012Validator(decoding_schema(schema, [VALUE_ID], [CHUNK_ID])).is_valid(claim)


def test_insufficient_evidence_cannot_render_a_positive_conclusion() -> None:
    claim = _finish()["claims"][0]
    claim.update(evidence_level="insufficient", text="Weekly training volume is definitely low.")
    value = Value.model_validate(_responses()[VOLUME]["values"][0])
    rendered = "\n".join(render_claims([claim], {VALUE_ID: value}))
    assert INSUFFICIENT_TEXT in rendered and "definitely" not in rendered
    assert "2 sets" in rendered


def test_premature_analysis_gets_precondition_feedback_and_can_be_retried(context: AgentContext) -> None:
    script = _Script([_call(VOLUME), _call(CHECK), _call(VOLUME), _finish()])

    result = script.run(context)

    assert [action for action, _ in script.calls] == [CHECK, VOLUME]
    assert result.stop_reason == "finished"
    assert result.trace[0].action == VOLUME
    assert not result.trace[0].dispatched
    assert result.trace[0].code == "precondition_failed"
    assert "precondition_failed" in script.prompts[1]


def test_explicit_and_implicit_defaults_are_the_same_tool_call(context: AgentContext) -> None:
    script = _Script([_call(CHECK), _call(LOAD), _call(LOAD, metric="tonnage"), {"action": "abstain"}])
    script.responses[CHECK] = SufficiencyResult(
        sufficient=True, allowed_analyses=["load_ratio"]
    ).model_dump(mode="json")
    script.responses[LOAD] = LoadResult(tool_version="uncoupled_load_analyzer-1.0.0").model_dump(mode="json")

    result = script.run(context)

    assert script.calls == [(CHECK, {}), (LOAD, {"metric": "tonnage"})]
    remaining = Draft202012Validator(script.schemas[2])
    assert not remaining.is_valid(_call(CHECK))
    assert not remaining.is_valid(_call(LOAD))
    assert not remaining.is_valid(_call(LOAD, metric="tonnage"))
    assert remaining.is_valid(_call(LOAD, metric="rpe_weighted"))
    assert result.stop_reason == "abstained"
    duplicate = result.trace[2]
    assert duplicate.action == LOAD and not duplicate.dispatched
    assert duplicate.code is not None
    assert duplicate.code in script.prompts[3]


def test_decoding_removes_only_completed_exercise_calls() -> None:
    schema = build_action_schema(
        TOOL_SCHEMAS, allowed_exercise_ids=[BENCH, SQUAT], allowed_hypotheses=list(HypothesisLabel),
    )
    calls = {STRENGTH: [{"exercise_id": BENCH}]}
    remaining = Draft202012Validator(decoding_schema(schema, [], [], calls))
    assert not remaining.is_valid(_call(STRENGTH, exercise_id=BENCH))
    assert remaining.is_valid(_call(STRENGTH, exercise_id=SQUAT))
    assert Draft202012Validator(schema).is_valid(_call(STRENGTH, exercise_id=BENCH))


def test_step_budget_counts_rejected_proposals_and_stops_generation(context: AgentContext, tmp_path: Path) -> None:
    script = _Script([_call(VOLUME), _call(VOLUME), _call(VOLUME), _call(CHECK)])

    result = script.run(context, _config(tmp_path, max_steps=3))

    assert result.stop_reason == "step_budget"
    assert len(result.trace) == len(script.prompts) == 3
    assert len(script.actions) == 1
    assert not script.calls
    assert not result.claims


def test_local_selector_requests_generation_stop_when_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    started = Event()
    stopped = Event()

    class Generator:
        def __init__(self, *_: object) -> None:
            pass

        def __call__(self, _prompt: str, *, stopping_criteria: list[Any]) -> str:
            started.set()
            deadline = monotonic() + 2
            while monotonic() < deadline:
                if stopping_criteria[0](None, None):
                    stopped.set()
                    return ""
                sleep(0.01)
            return ""

    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(StoppingCriteriaList=list))
    monkeypatch.setattr(run_baseline, "Generator", Generator)
    monkeypatch.setattr(run_baseline, "chat_prompt", lambda _tokenizer, prompt: prompt)
    select = make_action_selector(object(), object())

    async def cancel() -> None:
        active = asyncio.create_task(select("choose an action", {}))
        assert await asyncio.to_thread(started.wait, 1)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await active
        assert await asyncio.to_thread(stopped.wait, 1)

    asyncio.run(cancel())


@pytest.mark.parametrize("stage", ["selector", "dispatcher"])
def test_timeout_interrupts_the_active_stage(context: AgentContext, tmp_path: Path, stage: str) -> None:
    config = _config(tmp_path, timeout_seconds=0.2)
    script = _Script([_call(CHECK)])
    stopped = False

    async def stall(*_: object) -> str:
        nonlocal stopped
        try:
            await asyncio.Event().wait()
        finally:
            stopped = True
        raise AssertionError("an unset event cannot resume the operation")

    async def run() -> ControllerBResult:
        return await asyncio.wait_for(
            run_controller_b(
                context,
                tool_schemas=TOOL_SCHEMAS,
                select_action=stall if stage == "selector" else script.select,
                dispatch=stall if stage == "dispatcher" else script.dispatch,
                config_path=config,
            ),
            timeout=3,
        )

    result = asyncio.run(run())

    assert result.stop_reason == "timeout"
    assert stopped
    assert not result.claims


def test_action_schema_and_dispatch_reject_trusted_arguments_and_out_of_scope_exercises(
    context: AgentContext,
) -> None:
    attack = _call(CHECK, log_id="other", allowed_exercise_ids=[SQUAT])
    out_of_scope = _call(STRENGTH, exercise_id=SQUAT)
    script = _Script([attack, _call(CHECK), out_of_scope, _call(LOAD), {"action": "abstain"}])

    result = script.run(context)

    validator = Draft202012Validator(script.schemas[0])
    assert validator.is_valid(_call(CHECK))
    assert validator.is_valid(_call(STRENGTH, exercise_id=BENCH))
    assert not validator.is_valid(attack)
    assert not validator.is_valid(out_of_scope)
    assert not validator.is_valid(_call("ingest_workout_log", path="fixture.csv"))
    assert script.calls == [(CHECK, {})]
    assert not result.trace[0].dispatched
    assert not result.trace[2].dispatched
    assert not result.trace[3].dispatched
    assert result.stop_reason == "abstained"
    assert result.abstention == "full"


@pytest.mark.parametrize(
    "invalid_claim",
    [_finish(value_id="v_missing_0001"), _finish(chunk_id="syn01#c99")],
)
def test_finish_rejects_references_that_were_not_observed(
    context: AgentContext, invalid_claim: dict[str, Any]
) -> None:
    script = _Script([_call(CHECK), _call(VOLUME), invalid_claim, _finish()])

    result = script.run(context)

    assert result.stop_reason == "finished"
    assert len(script.prompts) == 4
    assert result.trace[2].action == "finish"
    assert result.trace[2].code is not None
    assert result.trace[2].code in script.prompts[3]
    assert result.claims[0].numbers == [VALUE_ID]
    assert not result.claims[0].citations


@pytest.mark.parametrize("invent_number", [False, True])
def test_analyze_verifies_model_claims(write, signals, monkeypatch, invent_number: bool) -> None:
    question = "Is my bench press progressing?"

    async def select(prompt, schema):
        state = json.loads(prompt.split("\n")[-1])
        assert state["question"] == question
        observations = state["observations"]
        if not observations:
            return json.dumps(_call(CHECK))
        if len(observations) == 1:
            assert "e1rm_trend" in observations[0]["summary"]["allowed_analyses"]
            return json.dumps(_call(STRENGTH, exercise_id=BENCH))
        summary = observations[-1]["summary"]
        assert "rpe_drift" not in summary
        slope = summary["e1rm_slope"]["value_id"]
        return json.dumps({"action": "finish", "claims": [{
            "hypothesis_label": "stagnant_load_progression", "evidence_level": "weak",
            "exercise_id": BENCH, "numbers": [slope], "citations": [],
            "text": "The slope was 999 kg per week." if invent_number else "The estimated strength trend was flat.",
        }]})

    monkeypatch.setattr(controller_b, "controller_model", lambda: (None, None))
    monkeypatch.setattr(controller_b, "make_action_selector", lambda *_: select)
    path = write(sessions(BENCH_NAME, [0, 7, 14, 21]))
    answer = analyze(path, question, controller="B", signals=signals, transport="in_process")
    assert answer.tool_calls == ["ingest_workout_log", CHECK, STRENGTH]
    assert answer.stop_reason == "finished"
    assert [s.action for s in answer.trace] == [CHECK, STRENGTH, "finish"]
    assert answer.labels is not None
    if invent_number:
        assert answer.verification == "none"
        assert not answer.labels.hypotheses and answer.labels.abstention.abstain == "full"
        assert "999" not in answer.text
    else:
        assert answer.verification == "verified"
        hypothesis, = answer.labels.hypotheses
        assert hypothesis.exercise_id == BENCH and hypothesis.value_ids[0] in answer.trace[1].value_ids
        assert "estimated strength trend was flat" in answer.text


def test_analyze_reports_exhausted_budget(write, signals, monkeypatch) -> None:
    async def repeat_check(prompt, schema):
        return json.dumps(_call(CHECK))

    monkeypatch.setattr(controller_b, "controller_model", lambda: (None, None))
    monkeypatch.setattr(controller_b, "make_action_selector", lambda *_: repeat_check)
    path = write(sessions(BENCH_NAME, [0, 7, 14, 21]))
    answer = analyze(path, controller="B", signals=signals, transport="in_process")
    assert answer.tool_calls == ["ingest_workout_log", CHECK]
    assert answer.stop_reason == "step_budget" and answer.trace[-1].code == "repeated_call"
    assert answer.labels.abstention.abstain == "full" and "step limit" in answer.text
