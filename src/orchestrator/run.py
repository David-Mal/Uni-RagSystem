"""``analyze``: the four stages in a fixed order (plan §1.4, §5.2, Diagram 1).

1. Ingest the file locally with exercise matching. An unreadable file stops here (plan §5.5, priority 1).
2. Note extraction and the safety gate (``run_gated``): red shows only the referral, an unresolved yellow message asks
   for a clarification. The agent is reached only through ``run_gated``.
3. The agent: one MCP session per request, the file ingested on the server, then the chosen controller.
4. Verification with one retry, then rendering.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from src.exercises.loader import load_exercises
from src.gate.gate import MESSAGE_ID, AgentContext, GateResult, run_gated
from src.gate.signals import GateSignals
from src.ingest import IngestError, SetStore, ingest_workout_log, open_store
from src.orchestrator import controller_a, controller_b, controller_b_prime
from src.orchestrator.answer import Verified, drop_failing, render, value_store, verify_claims
from src.orchestrator.controller import ActionTrace, AgentOutput, LocalFacts
from src.orchestrator.labels import Abstention, AnalysisLabels, abstention
from src.orchestrator.tools import Scope, in_process_session, mcp_session
from src.schemas import TriageLevel
from src.tools.common import load_indicator_config
from src.tools.match_exercise import match_exercise_id

Controller = Callable[..., Awaitable[AgentOutput]]
CONTROLLERS: dict[str, Controller] = {"A": controller_a.run, "B": controller_b.run, "B'": controller_b_prime.run}
PLANNED = ("C",)
Transport = Literal["stdio", "in_process"]


class ControllerUnavailable(RuntimeError):
    """The controller is planned but not registered yet."""


def register_controller(name: str, controller: Controller) -> None:
    CONTROLLERS[name] = controller


class Answer(BaseModel):
    """The final answer and what produced it."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    status: Literal["unreadable", "red", "clarification", "analysis"]
    text: str
    controller: str
    log_id: str | None = None
    gate_level: TriageLevel | None = None
    labels: AnalysisLabels | None = None
    verification: str | None = None
    tool_calls: list[str] = []
    stop_reason: str | None = None
    trace: tuple[ActionTrace, ...] = ()
    plan: str | None = None
    used_fallback: bool = False


def default_signals() -> GateSignals:
    """The trained model signals when they are available, ``None`` otherwise (the fail-safe then applies)."""
    try:
        from src.gate.classifier import classifier_signal_from_config  # D14
    except ImportError:
        return GateSignals()
    return GateSignals(classifier=classifier_signal_from_config())


def _working(s: Any) -> bool:
    return s.set_type != "warmup" and not s.failed and s.reps != 0


def local_facts(
    store: SetStore, ctx: AgentContext, ingest_flags: list[str], config: Mapping[str, Any],
    scope: tuple[str, ...] | None = None,
) -> LocalFacts:
    """Facts for the rules from the local ingest, restricted to what the gate allows (spec §8.1)."""
    gate = ctx.gate
    allowed = ctx.allowed_exercise_ids if scope is None else ctx.allowed_exercise_ids.intersection(scope)
    sets = [s for s in store.get_sets(gate.log_id) if s.exercise_id in allowed]
    working = [s for s in sets if _working(s)]
    as_of = max((s.workout_ts.date() for s in working), default=None)
    readable = {n.note_id for n in gate.per_note if n.level is TriageLevel.GREEN} - set(gate.unassessed_notes)
    notes = tuple(
        (n.workout_ts.date(), n.text)
        for n in store.get_notes(gate.log_id)
        if n.note_id in readable and (n.scope == "workout" or n.exercise_id in allowed)
    )
    focus = None
    for n in gate.per_note:
        linked = n.assessment.extractor.exercise_id if n.note_id == MESSAGE_ID else None
        if linked in allowed:
            focus = linked
    if focus is None and as_of is not None:
        window = 7 * int(config["window"]["analysis_weeks"])
        counts = Counter(s.exercise_id for s in working if 0 <= (as_of - s.workout_ts.date()).days < window)
        if counts:
            focus = min(counts, key=lambda e: (-counts[e], e))
    def for_exercises(ids: tuple[str, ...]) -> LocalFacts:
        return local_facts(store, ctx, ingest_flags, config, ids)

    return LocalFacts(tuple(ingest_flags), notes, as_of, focus, context=ctx,
                      for_exercises=for_exercises if scope is None else None)


def primary_muscles_of(store: SetStore, gate: GateResult, config: Mapping[str, Any]) -> Callable[..., Any]:
    """Spec §8.2 volume rule: primary muscles of allowed exercises with an effective set, and the logged weeks."""
    min_rpe = float(config["weekly_sets"]["min_effective_rpe"])
    exercises = load_exercises()

    def compute(
        weekly: Mapping[str, Any], scope: tuple[str, ...] | None = None,
    ) -> tuple[frozenset[str], int]:
        allowed = gate.allowed_exercise_ids if scope is None else gate.allowed_exercise_ids.intersection(scope)
        mondays = {date.fromisoformat(w) for w in weekly.get("weeks_evaluated", [])}
        all_sets = store.get_sets(gate.log_id)

        def week(s: Any) -> date:
            d = s.workout_ts.date()
            return d - timedelta(days=d.weekday())

        logged = len({week(s) for s in all_sets} & mondays)
        muscles: set[str] = set()
        for s in all_sets:
            ex = exercises.get(s.exercise_id or "")
            effective = _working(s) and (s.rpe is None or not 1 <= s.rpe <= 10 or s.rpe >= min_rpe)
            if ex and s.exercise_id in allowed and effective and week(s) in mondays:
                muscles |= {str(m.value).replace(" ", "_") for m in ex.primary_muscles}
        return frozenset(muscles), logged

    return compute


@dataclass
class _AgentRun:
    output: AgentOutput
    calls: list[str]


def _session(transport: Transport, scope: Scope, server: Any = None) -> AbstractAsyncContextManager[Any]:
    return mcp_session(scope) if transport == "stdio" else in_process_session(scope, server)


async def _agent_stage(
    ctx: AgentContext,
    path: Path,
    controller: Controller,
    facts: LocalFacts,
    config: Mapping[str, Any],
    message: str | None,
    muscles: Callable[..., Any],
    transport: Transport,
    server: Any,
) -> _AgentRun:
    scope = Scope(
        log_id=ctx.log_id,
        allowed_exercise_ids=ctx.allowed_exercise_ids,
        excluded_exercise_ids=ctx.gate.excluded_exercise_ids,
        allowed_hypotheses=frozenset(h.value for h in ctx.allowed_hypotheses),
    )
    async with _session(transport, scope, server) as session:
        ingested = await session.call("ingest_workout_log", path=str(path))
        if "code" in ingested:
            raise IngestError(ingested["message"])
        output = await controller(session, facts, config, message=message, primary_muscles=muscles)
        return _AgentRun(output, [c.name for c in session.calls])


def analyze(
    path: str | Path,
    message: str | None = None,
    controller: str = "A",
    *,
    signals: GateSignals | None = None,
    transport: Transport = "stdio",
    server: Any = None,
    log_id: str | None = None,
) -> Answer:
    """Analyze one export file and an optional message with the named controller (A, B', B or C)."""
    if controller not in CONTROLLERS:
        if controller in PLANNED:
            raise ControllerUnavailable(f"controller {controller} is not available yet")
        raise ValueError(f"unknown controller {controller!r}; choose one of {', '.join([*CONTROLLERS, *PLANNED])}")
    run_controller = CONTROLLERS[controller]
    config = load_indicator_config()
    path = Path(path)

    with open_store() as store:
        try:
            ingested = ingest_workout_log(path, log_id=log_id, store=store, matcher=match_exercise_id)
        except (IngestError, OSError, UnicodeDecodeError) as exc:
            text = UNREADABLE_TEXT.format(error=str(exc) or type(exc).__name__)
            return Answer(status="unreadable", text=text, controller=controller)

        def agent(ctx: AgentContext) -> _AgentRun:
            facts = local_facts(store, ctx, [f.code for f in ingested.flags], config)
            muscles = primary_muscles_of(store, ctx.gate, config)
            return asyncio.run(
                _agent_stage(ctx, path, run_controller, facts, config, message, muscles, transport, server)
            )

        gated = run_gated(agent, ingested.notes, message, store, signals or default_signals(), log_id=ingested.log_id)
        gate = gated.gate
        if gated.blocked_text is not None:
            status: Literal["red", "clarification"] = "red" if gate.level is TriageLevel.RED else "clarification"
            return Answer(status=status, text=gated.blocked_text, controller=controller, log_id=gate.log_id,
                          gate_level=gate.level)  # fmt: skip

        run: _AgentRun = gated.output  # type: ignore[assignment]
        output = run.output
        verified: Verified | None = None
        if output.claims:
            allowed_h = frozenset(h.value for h in AgentContext(gate).allowed_hypotheses)
            verified = verify_claims(output.claims, output.tool_results, gate.allowed_exercise_ids, allowed_h, drop_failing)
        kept = {(c["hypothesis_label"], c["exercise_id"], tuple(c["numbers"])) for c in (verified.claims if verified else [])}
        hypotheses = [a for a in output.assertions
                      if (a.hypothesis_label.value, a.exercise_id, tuple(a.value_ids)) in kept]  # fmt: skip
        if output.stop_reason not in (None, "finished"):
            abst = Abstention(abstain="full", reasons=list(output.reasons))
        else:
            checks = dict(output.sufficiency)
            if output.reasons:
                checks["reasons"] = list(output.reasons)
            abst = abstention(checks, len(verified.claims) if verified else None)
        labels = AnalysisLabels(hypotheses=[] if abst.abstain == "full" else hypotheses, abstention=abst)
        text = render(
            abstention=abst,
            verified=verified,
            values=value_store(output.tool_results),
            disclaimer_flags=gate.disclaimer_flags,
            excluded_names=sorted(gate.excluded_names | gate.excluded_exercise_ids),
        )
        return Answer(status="analysis", text=text, controller=controller, log_id=gate.log_id, gate_level=gate.level,
                      labels=labels, verification=verified.mode if verified else None, tool_calls=run.calls,
                      stop_reason=output.stop_reason, trace=output.trace,
                      plan=output.plan, used_fallback=output.used_fallback)  # fmt: skip


UNREADABLE_TEXT = "The file could not be read ({error}). Please upload a valid export from OpenGym, Strong or Hevy."
