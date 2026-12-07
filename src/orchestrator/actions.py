"""Action schema of the agent, built from the MCP tool list (plan §5.7).

Each tool's input schema becomes one branch keyed on the tool name, without the arguments the orchestrator injects;
``finish`` and ``abstain`` are added. Constrained decoding (controllers B', B) decodes against this schema, so actions
cannot drift from the server.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.orchestrator.tools import Scope

INJECTED = ("log_id", "allowed_exercise_ids", "excluded_exercise_ids", "allowed_hypotheses")
"""Arguments the model never sets: the orchestrator fills them from the gate output."""

NOT_AN_AGENT_ACTION = ("ingest_workout_log",)
"""The orchestrator ingests before the gate; the agent never ingests."""

FINISH = {
    "type": "object",
    "properties": {"action": {"const": "finish"}},
    "required": ["action"],
    "additionalProperties": False,
}
ABSTAIN = {
    "type": "object",
    "properties": {"action": {"const": "abstain"}, "reasons": {"type": "array", "items": {"type": "string"}}},
    "required": ["action", "reasons"],
    "additionalProperties": False,
}


def _strip(schema: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(schema))
    props = out.get("properties", {})
    for name in INJECTED:
        props.pop(name, None)
    out["required"] = [r for r in out.get("required", []) if r not in INJECTED]
    out["additionalProperties"] = False
    return out


def action_schema(tools: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One ``oneOf`` branch per agent tool (``{"action": name, "arguments": {...}}``), plus finish and abstain."""
    branches = []
    for tool in sorted(tools, key=lambda t: t["name"]):
        if tool["name"] in NOT_AN_AGENT_ACTION:
            continue
        branches.append(
            {
                "type": "object",
                "properties": {"action": {"const": tool["name"]}, "arguments": _strip(tool["input_schema"])},
                "required": ["action", "arguments"],
                "additionalProperties": False,
            }
        )
    return {"oneOf": [*branches, FINISH, ABSTAIN]}


def inject(name: str, arguments: Mapping[str, Any], schema: Mapping[str, Any], scope: Scope) -> dict[str, Any]:
    """Arguments for ``call_tool``: the caller's, with every injected field the tool accepts overwritten by the scope.

    ``ingest_workout_log`` is called by the orchestrator itself and gets only the ``log_id``.
    """
    accepted = set(schema.get("properties", {}))
    args = {k: v for k, v in arguments.items() if k not in INJECTED}
    if "log_id" in accepted:
        args["log_id"] = scope.log_id
    if name == "ingest_workout_log":
        return args
    if "allowed_exercise_ids" in accepted:
        requested = arguments.get("allowed_exercise_ids")
        allowed = scope.allowed_exercise_ids if requested is None else scope.allowed_exercise_ids & set(requested)
        args["allowed_exercise_ids"] = sorted(allowed)
    if "excluded_exercise_ids" in accepted:
        args["excluded_exercise_ids"] = sorted(scope.excluded_exercise_ids)
    if "allowed_hypotheses" in accepted:
        args["allowed_hypotheses"] = sorted(scope.allowed_hypotheses)
    return args
