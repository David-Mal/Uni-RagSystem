"""D12 rules, claim text and citations for deterministic analyses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.orchestrator.controller import AgentOutput, LocalFacts
from src.orchestrator.labels import HypothesisAssertion, RuleInputs, assert_hypotheses
from src.orchestrator.tools import ToolSession
from src.schemas import EvidenceLevel, HypothesisLabel

CLAIM_TEXT: dict[HypothesisLabel, str] = {
    HypothesisLabel.INSUFFICIENT_WEEKLY_VOLUME: "Weekly effective sets for this muscle are below the configured band.",
    HypothesisLabel.FATIGUE_ACCUMULATION: "RPE at comparable load rose while the strength trend did not rise with it.",
    HypothesisLabel.STAGNANT_LOAD_PROGRESSION: "The estimated one-rep max is flat or falling over the analysis window.",
    HypothesisLabel.LOAD_SPIKE: "Recent load is high relative to the weeks before it (a heuristic, not a risk score).",
    HypothesisLabel.INCONSISTENT_FREQUENCY: "There is a long gap between training days in the analysis window.",
    HypothesisLabel.LOGGING_QUALITY_ISSUE: "Some logged values are missing, mixed or implausible.",
    HypothesisLabel.CONFOUNDER_PRESENT: "Your notes or message mention sleep loss, illness or travel.",
}
INSUFFICIENT_TEXT = "The log does not hold enough data to test this for the exercise you focus on."

QUERY: dict[HypothesisLabel, str] = {
    HypothesisLabel.INSUFFICIENT_WEEKLY_VOLUME: "weekly training volume effective sets per muscle",
    HypothesisLabel.FATIGUE_ACCUMULATION: "RPE drift at comparable load and accumulated fatigue",
    HypothesisLabel.STAGNANT_LOAD_PROGRESSION: "progressive overload and stagnating estimated one repetition maximum",
    HypothesisLabel.LOAD_SPIKE: "acute and chronic training load uncoupled ratio",
    HypothesisLabel.INCONSISTENT_FREQUENCY: "training frequency and gaps between sessions",
    HypothesisLabel.LOGGING_QUALITY_ISSUE: "logging RPE and training data quality",
    HypothesisLabel.CONFOUNDER_PRESENT: "sleep illness and travel as confounders of training progress",
}


def claim_for(a: HypothesisAssertion, citations: list[str]) -> dict[str, Any]:
    """The claim of one assertion: its label, level, exercise, value ids and a fixed text."""
    text = INSUFFICIENT_TEXT if a.evidence_level is EvidenceLevel.INSUFFICIENT else CLAIM_TEXT[a.hypothesis_label]
    return {
        "hypothesis_label": a.hypothesis_label.value,
        "evidence_level": a.evidence_level.value,
        "exercise_id": a.exercise_id,
        "numbers": list(a.value_ids),
        "citations": citations,
        "text": text,
    }


async def rule_output(
    session: ToolSession,
    facts: LocalFacts,
    config: Mapping[str, Any],
    *,
    message: str | None,
    primary_muscles: Any,
    sufficiency: dict[str, Any],
    weekly: dict[str, Any] | None,
    e1rm: dict[str, dict[str, Any]],
    load: dict[str, Any] | None,
    scope: tuple[str, ...] | None = None,
) -> AgentOutput:
    """Apply the shared rules to the analyses actually run and retrieve once per asserted label."""
    results = [sufficiency, *(r for r in (weekly, *e1rm.values(), load) if r is not None)]
    muscles, logged_weeks = frozenset(), 0
    if primary_muscles and weekly:
        muscles, logged_weeks = primary_muscles(weekly) if scope is None else primary_muscles(weekly, scope)
    inputs = RuleInputs(
        sufficiency=sufficiency, config=config, weekly=weekly, e1rm=e1rm, load=load,
        ingest_flags=facts.ingest_flags, notes=facts.notes, message=message, as_of=facts.as_of,
        focus_exercise=facts.focus_exercise, primary_muscles=frozenset(muscles), logged_weeks=logged_weeks,
    )  # fmt: skip
    assertions = assert_hypotheses(inputs)

    citations: dict[HypothesisLabel, list[str]] = {}
    arguments = {} if scope is None else {"allowed_exercise_ids": list(scope)}
    for label in dict.fromkeys(a.hypothesis_label for a in assertions):
        found = await session.call("retrieve_knowledge", query=QUERY[label], k=3, **arguments)
        results.append(found)
        citations[label] = [c["chunk_id"] for c in found.get("chunks", [])]
    claims = [claim_for(a, citations.get(a.hypothesis_label, [])) for a in assertions]
    return AgentOutput(sufficiency, assertions, claims, results)
