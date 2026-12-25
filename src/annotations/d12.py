"""Validate the published D12 JSON contract, without assigning expected labels.

Shared wire format with Fi2/Fi9 PR #158; independent of simulator classes. That
PR can delegate its payload/reference checks here after integration. No IDs are
allocated and no cross-run counter ordering or label truth is inferred.
"""

from collections.abc import Collection, Mapping, Sequence
import math
import re

from src.exercises.loader import Muscle
from src.schemas.enums import EvidenceLevel, HypothesisLabel
from src.schemas.models import EXERCISE_ID_PATTERN, VALUE_ID_PATTERN

LABELS = tuple(label.value for label in HypothesisLabel)
EXERCISE_LABELS = frozenset(LABELS[1:3])
REASON_CHECKS = ("matched_exercises", "gap", "history", "sessions", "rpe_coverage", "comparable_load", "no_verified_claim")


def nonempty(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} requires nonempty text")


def exact_fields(value: object, fields: Collection[str], name: str) -> None:
    if not isinstance(value, Mapping) or set(value) != set(fields):
        raise ValueError(f"invalid {name} fields")


def exercise(value: object, known_ids: Collection[str], *, nullable: bool = True) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or value == "unknown" or not re.fullmatch(EXERCISE_ID_PATTERN, value) or value not in known_ids:
        raise ValueError("annotation exercise must be a matched canonical D7 ID")


def validate_analysis(analysis: object, values: Sequence[Mapping], known_ids: Collection[str]) -> None:
    """Shape, scopes and actual supplied reference inventory only, not semantics.

    Inventories may be a referenced subset of an actual run: IDs must be positive
    public-format IDs, but this consumer never reconstructs a producer's counter.
    """
    exact_fields(analysis, ("hypotheses", "abstention"), "analysis")
    hypotheses = analysis["hypotheses"]
    if not isinstance(hypotheses, (list, tuple)):
        raise ValueError("hypotheses must be an array")
    abstention = analysis["abstention"]
    exact_fields(abstention, ("abstain", "reasons"), "abstention")
    if abstention["abstain"] not in ("full", "partial", "none") or not isinstance(abstention["reasons"], (list, tuple)):
        raise ValueError("invalid D12 abstention")
    for reason in abstention["reasons"]:
        nonempty(reason, "abstention reason")
    if len(set(abstention["reasons"])) != len(abstention["reasons"]):
        raise ValueError("duplicate abstention reasons")
    if (abstention["abstain"] == "none") != (not abstention["reasons"]):
        raise ValueError("none has no reasons; partial/full require reasons")
    if abstention["abstain"] == "full" and hypotheses:
        raise ValueError("full abstention requires empty hypotheses")
    inventory, semantic_keys = {}, set()
    for value in values:
        exact_fields(value, ("value_id", "name", "value", "exercise_id", "muscle", "unit"), "evidence value")
        name, identifier = value["name"], value["value_id"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9_]+", name) or not isinstance(identifier, str) or not re.fullmatch(
            VALUE_ID_PATTERN, identifier
        ) or not re.fullmatch(rf"v_{re.escape(name)}_[0-9]{{4,}}", identifier) or int(identifier.rsplit("_", 1)[1]) < 1:
            raise ValueError("invalid actual evidence identifier/name")
        if type(value["value"]) not in (int, float) or (type(value["value"]) is float and not math.isfinite(value["value"])):
            raise ValueError("evidence value must be finite numeric data")
        exercise(value["exercise_id"], known_ids)
        if value["muscle"] is not None:
            Muscle(value["muscle"])
        if value["unit"] is not None:
            nonempty(value["unit"], "value unit")
        key = name, value["exercise_id"], value["muscle"]
        if identifier in inventory or key in semantic_keys:
            raise ValueError("duplicate or ambiguous evidence inventory")
        inventory[identifier] = value
        semantic_keys.add(key)
    keys, order = set(), []
    for hypothesis in hypotheses:
        exact_fields(hypothesis, ("hypothesis_label", "evidence_level", "exercise_id", "muscle", "value_ids"), "hypothesis")
        label = HypothesisLabel(hypothesis["hypothesis_label"]).value
        level = EvidenceLevel(hypothesis["evidence_level"]).value
        eid, muscle, references = hypothesis["exercise_id"], hypothesis["muscle"], hypothesis["value_ids"]
        if (label in EXERCISE_LABELS) != (eid is not None) or (label == LABELS[0]) != (muscle is not None):
            raise ValueError("hypothesis has invalid exercise/muscle scope")
        exercise(eid, known_ids)
        if muscle is not None:
            Muscle(muscle)
        if level == "insufficient" and label not in LABELS[:3]:
            raise ValueError("D12 never assigns insufficient to this label")
        key = label, eid, muscle
        if key in keys:
            raise ValueError("duplicate (label, exercise_id, muscle)")
        keys.add(key)
        order.append((LABELS.index(label), eid or "", muscle or ""))
        if not isinstance(references, (list, tuple)) or any(not isinstance(ref, str) for ref in references) or len(set(references)) != len(references):
            raise ValueError("invalid hypothesis value_ids")
        names = {
            LABELS[0]: (f"weekly_sets_mean_{(muscle or '').replace(' ', '_')}",),
            LABELS[1]: ("rpe_drift_slope", "e1rm_slope"),
            LABELS[2]: ("e1rm_slope", "e1rm_sessions"),
            LABELS[3]: ("acute_chronic_ratio", "acute_load", "chronic_load_weekly"),
            LABELS[4]: ("largest_gap_days",), LABELS[5]: ("rpe_logged_sets", "window_working_sets"), LABELS[6]: (),
        }[label]
        actual = []
        for ref in references:
            if ref not in inventory:
                raise ValueError("missing actual evidence reference; never invent an ID")
            value = inventory[ref]
            if value["name"] not in names or (value["exercise_id"], value["muscle"]) != (eid, muscle):
                raise ValueError("evidence reference has wrong name or scope")
            actual.append(value["name"])
        available = tuple(name for name in names if (name, eid, muscle) in semantic_keys)
        if label == LABELS[5] and level == "supported":
            if references:
                raise ValueError("ingest flags/human unit corrections do not have numerical IDs")
        elif level == "insufficient" or (label == LABELS[1] and level == "weak"):
            if tuple(actual) != available:
                raise ValueError("reference existing applicable values in D12 order")
            if level == "weak" and (not actual or actual[0] != "rpe_drift_slope"):
                raise ValueError("weak fatigue requires actual drift evidence")
        elif tuple(actual) != names:
            raise ValueError("missing or unordered required evidence references")
    if order != sorted(order):
        raise ValueError("hypotheses must use canonical D12 label/exercise/muscle order")


def validate_gate_result(gate: str, analysis: object, values: Sequence[Mapping], reason_checks: Sequence[str], known_ids: Collection[str]) -> None:
    if gate not in ("green", "yellow", "red", "unreadable"):
        raise ValueError("invalid separate gate outcome")
    if gate in ("red", "unreadable"):
        if analysis is not None or values or reason_checks:
            raise ValueError("red/unreadable has no analysis, values or sufficiency reasons")
        return
    validate_analysis(analysis, values, known_ids)
    if any(check not in REASON_CHECKS for check in reason_checks) or len(set(reason_checks)) != len(reason_checks) or list(reason_checks) != sorted(reason_checks, key=REASON_CHECKS.index):
        raise ValueError("invalid or unordered sufficiency reason checks")
    if len(reason_checks) != len(analysis["abstention"]["reasons"]):
        raise ValueError("each supplied reason needs its ordered check metadata")
    if "rpe_coverage" in reason_checks and "comparable_load" in reason_checks:
        raise ValueError("check 5b is not evaluated after failed check 5a")
