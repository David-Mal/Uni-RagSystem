"""Action schema from the MCP tool list and injected arguments (plan §5.7, issue D13)."""

from __future__ import annotations

import asyncio

from src.mcp_server.schemas import TOOL_INPUT_MODELS
from src.orchestrator.actions import INJECTED, action_schema, inject
from src.orchestrator.tools import Scope, in_process_session

SCOPE = Scope("log_x", frozenset({"A", "B"}), frozenset({"C"}), frozenset({"load_spike"}))


def tools() -> list[dict]:
    async def listed() -> list[dict]:
        async with in_process_session(SCOPE) as session:
            return session.tools

    return asyncio.run(listed())


def test_action_schema_has_every_agent_tool_plus_finish_and_abstain() -> None:
    schema = action_schema(tools())
    names = [b["properties"]["action"]["const"] for b in schema["oneOf"]]
    assert names == [*sorted(set(TOOL_INPUT_MODELS) - {"ingest_workout_log"}), "finish", "abstain"]
    for branch in schema["oneOf"][:-2]:
        args = branch["properties"]["arguments"]
        assert not set(INJECTED) & set(args.get("properties", {})) and not set(INJECTED) & set(args["required"])
        assert args["additionalProperties"] is False


def test_injection_overrides_and_narrows_what_the_caller_passes() -> None:
    schemas = {t["name"]: t["input_schema"] for t in tools()}
    args = inject("compute_e1rm_and_drift", {"log_id": "other", "exercise_id": "A", "allowed_exercise_ids": ["B", "Z"]},
                  schemas["compute_e1rm_and_drift"], SCOPE)  # fmt: skip
    assert args == {"exercise_id": "A", "log_id": "log_x", "allowed_exercise_ids": ["B"]}
    k = inject("retrieve_knowledge", {"query": "q", "allowed_hypotheses": ["fatigue_accumulation"]},
               schemas["retrieve_knowledge"], SCOPE)  # fmt: skip
    assert k == {"query": "q", "allowed_exercise_ids": ["A", "B"], "excluded_exercise_ids": ["C"],
                 "allowed_hypotheses": ["load_spike"]}  # fmt: skip
    assert inject("ingest_workout_log", {"path": "p"}, schemas["ingest_workout_log"], SCOPE) == {"path": "p", "log_id": "log_x"}
