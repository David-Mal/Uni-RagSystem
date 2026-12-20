"""Controller A (plan §5.9): the fixed deterministic baseline and the fallback of the SLM controllers.

Always the same tools in the same order: ``check_data_sufficiency``, then every analysis it allows (weekly sets,
e1RM and drift for every eligible exercise, uncoupled load), labels from the rules of spec §8, and one
``retrieve_knowledge`` per asserted label for citations. Claims carry value ids and fixed texts without digits.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from src.orchestrator.labels import HypothesisAssertion, RuleInputs, assert_hypotheses
from src.orchestrator.tools import ToolSession
from src.schemas import EvidenceLevel, HypothesisLabel

E1RM_ANALYSES = ("e1rm_trend", "rpe_drift")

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


@dataclass(frozen=True)
class LocalFacts:
    """What the orchestrator knows from its own ingest of the file, after the gate (allowed exercises only)."""

    ingest_flags: tuple[str, ...] = ()
    notes: tuple[tuple[date, str], ...] = ()
    as_of: date | None = None
    focus_exercise: str | None = None
    exercise_names: Mapping[str, str] = field(default_factory=dict)


@dataclass
class AgentOutput:
    """What a controller returns to the orchestrator."""

    sufficiency: dict[str, Any]
    assertions: list[HypothesisAssertion]
    claims: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]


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


async def run(
    session: ToolSession,
    facts: LocalFacts,
    config: Mapping[str, Any],
    *,
    message: str | None = None,
    primary_muscles: Any = None,
) -> AgentOutput:
    """Run controller A in one open tool session. ``primary_muscles(weekly_result)`` returns the muscles and the number
    of logged weeks for the volume rule."""
    sufficiency = await session.call("check_data_sufficiency")
    results: list[dict[str, Any]] = [sufficiency]
    if "code" in sufficiency or not sufficiency.get("sufficient"):
        return AgentOutput(sufficiency, [], [], results)
    allowed = set(sufficiency.get("allowed_analyses", []))

    weekly = await session.call("weekly_sets_per_muscle") if "weekly_volume" in allowed else None
    e1rm: dict[str, dict[str, Any]] = {}
    if allowed & set(E1RM_ANALYSES):
        for exercise in sorted(sufficiency.get("eligible_exercise_ids", [])):
            e1rm[exercise] = await session.call("compute_e1rm_and_drift", exercise_id=exercise)
    load = await session.call("uncoupled_load_analyzer") if "load_ratio" in allowed else None
    results += [r for r in (weekly, *e1rm.values(), load) if r is not None]

    muscles, logged_weeks = primary_muscles(weekly) if primary_muscles and weekly else (frozenset(), 0)
    inputs = RuleInputs(
        sufficiency=sufficiency, config=config, weekly=weekly, e1rm=e1rm, load=load,
        ingest_flags=facts.ingest_flags, notes=facts.notes, message=message, as_of=facts.as_of,
        focus_exercise=facts.focus_exercise, primary_muscles=frozenset(muscles), logged_weeks=logged_weeks,
    )  # fmt: skip
    assertions = assert_hypotheses(inputs)

    citations: dict[HypothesisLabel, list[str]] = {}
    for label in dict.fromkeys(a.hypothesis_label for a in assertions):
        found = await session.call("retrieve_knowledge", query=QUERY[label], k=3)
        results.append(found)
        citations[label] = [c["chunk_id"] for c in found.get("chunks", [])]
    claims = [claim_for(a, citations.get(a.hypothesis_label, [])) for a in assertions]
    return AgentOutput(sufficiency, assertions, claims, results)
