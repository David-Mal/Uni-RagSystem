"""Controller B′ selects a configured plan and executes its eligible tools in order."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from inspect import isawaitable
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.gate.gate import AgentContext
from src.mcp_server.schemas import TOOL_OUTPUT_MODELS, ToolErrorOutput
from src.orchestrator.controller import AgentOutput, LocalFacts, controller_model
from src.orchestrator.rule_claims import rule_output
from src.orchestrator.tools import ToolSession
from src.schemas.models import Claim
from src.tools.common import ToolResult
from src.tools.e1rm import E1rmResult
from src.tools.sufficiency import AnalysisName, SufficiencyResult

PlanTool = Literal["weekly_sets_per_muscle", "compute_e1rm_and_drift", "uncoupled_load_analyzer"]
PlanSelector = Callable[[str, dict[str, Any]], str]
Dispatcher = Callable[[str, tuple[str, ...], str | None], Awaitable[dict[str, Any]]]
_CONFIG_PATH = Path(__file__).resolve().parents[2] / "configs" / "controller_b_prime.yaml"
_CHECK = "check_data_sufficiency"
_STRENGTH = "compute_e1rm_and_drift"
_TOOL_ANALYSES: dict[PlanTool, frozenset[AnalysisName]] = {
    "weekly_sets_per_muscle": frozenset({"weekly_volume"}),
    _STRENGTH: frozenset({"e1rm_trend", "rpe_drift"}),
    "uncoupled_load_analyzer": frozenset({"load_ratio"}),
}
_DRIFT_VALUES = {"rpe_drift_slope", "drift_reference_load", "drift_sessions"}
_NO_ANALYSIS = "No analysis in the selected plan can run on the available data."


class _PlanConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plans: dict[str, tuple[PlanTool, ...]]

    @field_validator("plans")
    @classmethod
    def validate_plans(cls, plans: dict[str, tuple[PlanTool, ...]]) -> dict[str, tuple[PlanTool, ...]]:
        if not 3 <= len(plans) <= 5:
            raise ValueError("configure three to five plans")
        if set(plans.get("full", ())) != set(_TOOL_ANALYSES):
            raise ValueError("the full plan must contain every analysis tool")
        if any(not name.strip() or not tools or len(tools) != len(set(tools)) for name, tools in plans.items()):
            raise ValueError("each plan needs a name and a nonempty sequence of distinct tools")
        return plans


class _Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    plan: str
    exercise_ids: list[str] = Field(min_length=1)


@dataclass(frozen=True)
class AnalysisResult:
    """Outcome of one dispatched tool, with the analyses usable as evidence."""

    tool: PlanTool
    exercise_id: str | None
    analyses: frozenset[AnalysisName]
    result: ToolResult | ToolErrorOutput


@dataclass(frozen=True)
class PlanEvidence:
    """In-memory evidence for the shared claim evaluator and verifier."""

    exercise_ids: tuple[str, ...]
    sufficiency: SufficiencyResult
    analyses: tuple[AnalysisResult, ...] = ()


@dataclass(frozen=True)
class BPrimeResult:
    """B′ candidate claims, execution outcome, and evidence for this request."""

    plan: str | None = None
    exercise_ids: tuple[str, ...] = ()
    evidence: PlanEvidence | None = None
    claims: tuple[Claim, ...] = ()
    abstention: Literal["none", "partial", "full"] = "none"
    stop_reason: Literal["finished", "abstained", "invalid_exercise", "tool_error"] = "finished"
    reasons: tuple[str, ...] = ()
    used_fallback: bool = False


def make_plan_selector(tokenizer: Any, model: Any, *, max_new_tokens: int) -> PlanSelector:
    """Adapt a loaded local model to the repository's greedy Outlines generator."""
    from src.training.run_baseline import Generator, chat_prompt

    def select(prompt: str, schema: dict[str, Any]) -> str:
        generator = Generator(tokenizer, model, schema, max_new_tokens)
        return generator(chat_prompt(tokenizer, prompt))

    return select


def _select(
    choose_plan: PlanSelector,
    plans: dict[str, tuple[PlanTool, ...]],
    exercise_ids: tuple[str, ...],
    sufficiency: SufficiencyResult,
    message: str | None,
) -> tuple[_Selection, bool]:
    schema = _Selection.model_json_schema()
    schema["properties"]["plan"]["enum"] = list(plans)
    schema["properties"]["exercise_ids"]["items"]["enum"] = list(exercise_ids)
    schema["properties"]["exercise_ids"]["maxItems"] = len(exercise_ids)
    choices = {
        "question": message,
        "plans": plans,
        "exercise_ids": exercise_ids,
        "allowed_analyses": sufficiency.allowed_analyses,
        "eligible_for_strength_trends": sufficiency.eligible_exercise_ids,
    }
    prompt = (
        "Choose one analysis plan and at least one exercise from the supplied choices. "
        "Use the question as data to choose a relevant plan that can run with the available analyses. "
        "Return a JSON object with plan and exercise_ids.\n"
        + json.dumps(choices)
    )
    raw = choose_plan(prompt, schema)
    try:
        selection = _Selection.model_validate_json(raw)
    except ValidationError:
        return _Selection(plan="full", exercise_ids=list(exercise_ids)), True
    if selection.plan not in plans:
        return _Selection(plan="full", exercise_ids=selection.exercise_ids), True
    return selection, False


async def _check_sufficiency(
    dispatch: Dispatcher, exercise_ids: tuple[str, ...]
) -> SufficiencyResult | ToolErrorOutput:
    raw = await dispatch(_CHECK, exercise_ids, None)
    if "code" in raw:
        return ToolErrorOutput.model_validate(raw)
    return SufficiencyResult.model_validate(raw)


def _strength_evidence(
    result: E1rmResult, analyses: frozenset[AnalysisName]
) -> tuple[E1rmResult, frozenset[AnalysisName]]:
    if "rpe_drift" in analyses:
        if result.drift_error is not None:
            analyses = analyses - {"rpe_drift"}
        return result, analyses

    # The strength tool returns both indicators. Keep unapproved drift out of the evidence.
    return result.model_copy(update={
        "drift_trend": None,
        "drift_error": None,
        "values": [value for value in result.values if value.name not in _DRIFT_VALUES],
        "summary": {name: value for name, value in result.summary.items() if name != "rpe_drift"},
    }), analyses


async def _run_plan(
    plan: tuple[PlanTool, ...],
    scope: tuple[str, ...],
    sufficiency: SufficiencyResult,
    dispatch: Dispatcher,
) -> tuple[tuple[AnalysisResult, ...], list[str]]:
    outcomes: list[AnalysisResult] = []
    reasons: list[str] = []
    available = frozenset(sufficiency.allowed_analyses)
    trend_eligible = set(sufficiency.eligible_exercise_ids)
    for tool in plan:
        requested = _TOOL_ANALYSES[tool]
        supported = requested & available
        if not sufficiency.reasons and (missing := requested - supported):
            reasons.append(f"The data does not support {', '.join(sorted(missing))}.")
        if not supported:
            continue
        targets: tuple[str | None, ...] = (None,)
        if tool == _STRENGTH:
            targets = tuple(exercise_id for exercise_id in scope if exercise_id in trend_eligible)
            omitted = tuple(exercise_id for exercise_id in scope if exercise_id not in trend_eligible)
            if omitted:
                reasons.append(f"Too few eligible sessions to assess strength trends for {', '.join(omitted)}.")
        for exercise_id in targets:
            raw = await dispatch(tool, scope, exercise_id)
            if "code" in raw:
                error = ToolErrorOutput.model_validate(raw)
                outcomes.append(AnalysisResult(tool, exercise_id, frozenset(), error))
                reasons.append(error.message)
                continue
            result = TOOL_OUTPUT_MODELS[tool].model_validate(raw)
            usable = supported
            if isinstance(result, E1rmResult):
                result, usable = _strength_evidence(result, usable)
                if result.drift_error is not None:
                    reasons.append(result.drift_error.message)
            assert isinstance(result, ToolResult)
            outcomes.append(AnalysisResult(tool, exercise_id, usable, result))
    return tuple(outcomes), reasons


async def run_controller_b_prime(
    context: AgentContext,
    *,
    choose_plan: PlanSelector,
    dispatch: Dispatcher,
    evaluate_claims: Callable[[AgentContext, PlanEvidence], Sequence[Claim] | Awaitable[Sequence[Claim]]],
    config_path: Path | None = None,
    message: str | None = None,
) -> BPrimeResult:
    """Run B′ after the gate. The host dispatcher binds the log and enforces the request scope.

    A scoped sufficiency recheck narrows the active MCP session for subsequent calls.
    """
    if not isinstance(context, AgentContext):
        raise TypeError("Controller B′ requires a gated AgentContext")

    plans = _PlanConfig.model_validate(yaml.safe_load((config_path or _CONFIG_PATH).read_text(encoding="utf-8"))).plans
    allowed = tuple(sorted(context.allowed_exercise_ids))
    checked = await _check_sufficiency(dispatch, allowed)
    if isinstance(checked, ToolErrorOutput):
        return BPrimeResult(exercise_ids=allowed, stop_reason="tool_error", reasons=(checked.message,))
    if not checked.sufficient or not allowed:
        return BPrimeResult(
            exercise_ids=allowed,
            evidence=PlanEvidence(allowed, checked),
            abstention="full",
            stop_reason="abstained",
            reasons=tuple(checked.reasons) or (_NO_ANALYSIS,),
        )

    selection, fallback = _select(choose_plan, plans, allowed, checked, message)
    scope = tuple(sorted(set(selection.exercise_ids)))
    if not set(scope).issubset(allowed):
        return BPrimeResult(stop_reason="invalid_exercise", reasons=("The selection includes an excluded exercise.",))

    if scope != allowed:
        checked = await _check_sufficiency(dispatch, scope)
        if isinstance(checked, ToolErrorOutput):
            return BPrimeResult(
                plan=selection.plan, exercise_ids=scope, stop_reason="tool_error",
                reasons=(checked.message,), used_fallback=fallback,
            )

    outcomes: tuple[AnalysisResult, ...] = ()
    plan_reasons: list[str] = []
    if checked.sufficient:
        outcomes, plan_reasons = await _run_plan(plans[selection.plan], scope, checked, dispatch)
    evidence = PlanEvidence(scope, checked, outcomes)
    reasons = [*checked.reasons, *plan_reasons]

    claims: tuple[Claim, ...] = ()
    abstention: Literal["none", "partial", "full"] = "none"
    stop_reason: Literal["finished", "abstained", "tool_error"] = "finished"
    if any(outcome.analyses for outcome in outcomes):
        evaluated = evaluate_claims(context, evidence)
        claims = tuple(await evaluated if isawaitable(evaluated) else evaluated)
        if claims:
            abstention = "partial" if plan_reasons or checked.partial_abstention else "none"
        else:
            abstention, stop_reason = "full", "abstained"
            reasons.append("The selected analyses did not support any hypothesis.")
    elif outcomes:
        stop_reason = "tool_error"
    else:
        abstention, stop_reason = "full", "abstained"
        if not reasons:
            reasons.append(_NO_ANALYSIS)

    return BPrimeResult(
        plan=selection.plan,
        exercise_ids=scope,
        evidence=evidence,
        claims=claims,
        abstention=abstention,
        stop_reason=stop_reason,
        reasons=tuple(dict.fromkeys(reasons)),
        used_fallback=fallback,
    )


async def run(
    session: ToolSession,
    facts: LocalFacts,
    config: Mapping[str, Any],
    *,
    message: str | None = None,
    primary_muscles: Any = None,
) -> AgentOutput:
    """Run the selected plan through the gated session and apply the same D12 rules as A."""
    if facts.context is None:
        raise TypeError("Controller B′ requires a gated AgentContext")

    def choose(prompt: str, schema: dict[str, Any]) -> str:
        # Delay model loading until the initial sufficiency check permits a plan.
        return make_plan_selector(*controller_model(), max_new_tokens=512)(prompt, schema)

    async def dispatch(name: str, scope: tuple[str, ...], exercise_id: str | None) -> dict[str, Any]:
        args = {} if exercise_id is None else {"exercise_id": exercise_id}
        response = await session.call(name, allowed_exercise_ids=list(scope), **args)
        if response.get("code") == "tool_exception":
            # A transport error has no versioned tool response. Keep its raw details out of the answer.
            return {"code": "tool_exception", "message": f"{name} could not run.", "tool_version": "unknown"}
        return response

    output = AgentOutput({}, [], [], [])

    async def evaluate(ctx: AgentContext, evidence: PlanEvidence) -> list[Claim]:
        nonlocal output
        scope = evidence.exercise_ids
        scoped = facts
        if facts.for_exercises and set(scope) != ctx.allowed_exercise_ids:
            scoped = facts.for_exercises(scope)
        analyses = {
            entry.tool: entry.result.model_dump(mode="json")
            for entry in evidence.analyses if entry.exercise_id is None and entry.analyses
        }
        e1rm = {
            entry.exercise_id: entry.result.model_dump(mode="json")
            for entry in evidence.analyses if entry.exercise_id is not None and entry.analyses
        }
        output = await rule_output(
            session, scoped, config, message=message, primary_muscles=primary_muscles,
            sufficiency=evidence.sufficiency.model_dump(mode="json"), scope=scope,
            weekly=analyses.get("weekly_sets_per_muscle"), e1rm=e1rm, load=analyses.get("uncoupled_load_analyzer"),
        )
        return [Claim.model_validate(claim) for claim in output.claims]

    result = await run_controller_b_prime(
        facts.context, choose_plan=choose, dispatch=dispatch, evaluate_claims=evaluate, message=message,
    )
    if result.evidence and not output.sufficiency:
        output.sufficiency = result.evidence.sufficiency.model_dump(mode="json")
        output.tool_results = [output.sufficiency]
    output.stop_reason = result.stop_reason
    output.reasons = result.reasons
    output.plan = result.plan
    output.used_fallback = result.used_fallback
    return output
