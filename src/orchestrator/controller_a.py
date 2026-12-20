"""Controller A (plan §5.9): the fixed deterministic baseline and the fallback of the SLM controllers.

Always the same tools in the same order: ``check_data_sufficiency``, then every analysis it allows (weekly sets,
e1RM and drift for every eligible exercise, uncoupled load), labels from the rules of spec §8, and one
``retrieve_knowledge`` per asserted label for citations. Claims carry value ids and fixed texts without digits.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.orchestrator.controller import AgentOutput, LocalFacts
from src.orchestrator.rule_claims import claim_for as claim_for, rule_output
from src.orchestrator.tools import ToolSession

E1RM_ANALYSES = ("e1rm_trend", "rpe_drift")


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
    if "code" in sufficiency or not sufficiency.get("sufficient"):
        return AgentOutput(sufficiency, [], [], [sufficiency])
    allowed = set(sufficiency.get("allowed_analyses", []))

    weekly = await session.call("weekly_sets_per_muscle") if "weekly_volume" in allowed else None
    e1rm: dict[str, dict[str, Any]] = {}
    if allowed & set(E1RM_ANALYSES):
        for exercise in sorted(sufficiency.get("eligible_exercise_ids", [])):
            e1rm[exercise] = await session.call("compute_e1rm_and_drift", exercise_id=exercise)
    load = await session.call("uncoupled_load_analyzer") if "load_ratio" in allowed else None
    return await rule_output(
        session, facts, config, message=message, primary_muscles=primary_muscles,
        sufficiency=sufficiency, weekly=weekly, e1rm=e1rm, load=load,
    )
