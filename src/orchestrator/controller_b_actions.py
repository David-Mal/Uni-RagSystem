"""Closed model-facing actions derived from the MCP session's advertised tools."""

from __future__ import annotations

import json
import math
from collections.abc import Collection, Mapping
from copy import deepcopy
from typing import Any

from jsonschema import Draft202012Validator

from src.orchestrator.actions import INJECTED
from src.schemas.enums import HypothesisLabel
from src.schemas.models import Claim

_MODEL_TOOLS = frozenset({
    "check_data_sufficiency",
    "weekly_sets_per_muscle",
    "compute_e1rm_and_drift",
    "uncoupled_load_analyzer",
    "retrieve_knowledge",
})
_HOST_ARGUMENTS = frozenset({
    *INJECTED,
    "bodyweight_kg",
    # Keep data windows and retrieval fan-out at the dispatcher/server defaults.
    "weeks",
    "k",
})


def _branch(name: str, **fields: dict[str, Any]) -> dict[str, Any]:
    properties = {"action": {"type": "string", "enum": [name]}, **fields}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _merge_definitions(target: dict[str, Any], new: Mapping[str, Any]) -> None:
    for name, definition in new.items():
        if name in target and target[name] != definition:
            raise ValueError(f"Conflicting action schema definition {name!r}")
        target[name] = definition


def build_action_schema(
    tool_schemas: Mapping[str, Mapping[str, Any]],
    *,
    allowed_exercise_ids: Collection[str],
    allowed_hypotheses: Collection[HypothesisLabel],
) -> dict[str, Any]:
    """Project advertised arguments into closed actions for this gated request."""
    exercises = sorted(set(allowed_exercise_ids))
    hypotheses = sorted({str(label) for label in allowed_hypotheses})
    definitions: dict[str, Any] = {}
    branches: list[dict[str, Any]] = []

    for name in sorted(_MODEL_TOOLS.intersection(tool_schemas)):
        arguments = deepcopy(dict(tool_schemas[name]))
        properties = {
            key: value for key, value in arguments.get("properties", {}).items() if key not in _HOST_ARGUMENTS
        }
        if "exercise_id" in properties:
            advertised_ids = properties["exercise_id"].get("enum", exercises)
            eligible = sorted(set(advertised_ids).intersection(exercises))
            if not eligible:
                continue
            properties["exercise_id"]["enum"] = eligible

        _merge_definitions(definitions, arguments.pop("$defs", {}))
        arguments.update(
            type="object",
            properties=properties,
            required=[key for key in arguments.get("required", ()) if key not in _HOST_ARGUMENTS],
            additionalProperties=False,
        )
        branches.append(_branch(name, arguments=arguments))

    if hypotheses:
        claim = Claim.model_json_schema()
        claim_definitions = claim.pop("$defs")
        claim_definitions["HypothesisLabel"]["enum"] = hypotheses
        _merge_definitions(definitions, claim_definitions)
        claim["properties"]["exercise_id"]["anyOf"] = [
            *([{"type": "string", "enum": exercises}] if exercises else []),
            {"type": "null"},
        ]
        branches.append(_branch("finish", claims={"type": "array", "items": claim, "minItems": 1}))

    branches.append(_branch("abstain"))
    schema: dict[str, Any] = {"oneOf": branches}
    if definitions:
        schema["$defs"] = definitions
    return schema


def decoding_schema(
    schema: dict[str, Any], value_ids: Collection[str], chunk_ids: Collection[str],
    calls: Mapping[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Keep generated numbers in the evidence IDs. The renderer supplies the actual values.

    The host still accepts and verifies externally supplied claims with matching numbers in their text.
    """
    constrained = deepcopy(schema)
    remaining = []
    for branch in constrained["oneOf"]:
        properties = branch["properties"]
        name = properties["action"]["enum"][0]
        previous = (calls or {}).get(name, [])
        if previous:
            arguments = properties["arguments"]
            options = arguments["properties"]
            if not options:
                continue  # No other way to call this tool.
            if len(options) == 1:
                key, field = next(iter(options.items()))
                if "enum" in field:
                    used = {args.get(key) for args in previous}
                    field["enum"] = [option for option in field["enum"] if option not in used]
                    if not field["enum"]:
                        continue
                    if field.get("default") in used:
                        arguments["required"] = [key]
        remaining.append(branch)
        claims = properties.get("claims")
        if claims:
            claim = claims["items"]
            fields = claim["properties"]
            # English prose only. The verifier also treats subscripts and fractions as numeric.
            # Outlines prioritizes minLength over pattern, so enforce nonempty text in the pattern itself.
            fields["text"] = {"type": "string", "pattern": r"^[A-Za-z][A-Za-z ,.'()!?-]*$"}
            for name, ids in (("numbers", value_ids), ("citations", chunk_ids)):
                if ids:
                    fields[name]["items"] = {"type": "string", "enum": sorted(ids)}
                else:
                    fields[name]["maxItems"] = 0
                claim["required"].append(name)
    constrained["oneOf"] = remaining
    return constrained


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("An action cannot contain duplicate fields.")
    return result


def _finite_float(literal: str) -> float:
    value = float(literal)
    if not math.isfinite(value):
        raise ValueError("An action cannot contain non-finite numbers.")
    return value


def parse_action(raw: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Validate a model action and apply advertised defaults before execution or deduplication."""
    action = json.loads(raw, object_pairs_hook=_unique_object, parse_float=_finite_float, parse_constant=_finite_float)
    if not Draft202012Validator(schema).is_valid(action):
        raise ValueError("The action does not match the allowed schema.")
    if "arguments" not in action:
        return action

    branch = next(
        option for option in schema["oneOf"] if option["properties"]["action"]["enum"] == [action["action"]]
    )
    arguments = action["arguments"]
    for name, field in branch["properties"]["arguments"]["properties"].items():
        if name not in arguments and "default" in field:
            arguments[name] = deepcopy(field["default"])
        if name in arguments and field.get("type") == "integer":
            arguments[name] = int(arguments[name])
    return action
