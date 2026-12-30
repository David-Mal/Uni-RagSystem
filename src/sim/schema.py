"""Simulation annotation contract, not a canonical ingest or tool result model.

Only the architecture's established labels, evidence levels and gate colors are
closed vocabularies here. No evidence, gate result or abstention is inferred.
"""

from dataclasses import dataclass, field, fields
from collections.abc import Mapping
import json
import math
import re
from types import MappingProxyType
from src.schemas.enums import EvidenceLevel, HypothesisLabel, TriageLevel
from src.schemas.models import EXERCISE_ID_PATTERN, VALUE_ID_PATTERN

GateOutcome = TriageLevel  # Preserve the shared F2 color enum; unreadable is a file outcome.
HYPOTHESIS_LABELS: tuple[str, ...] = tuple(item.value for item in HypothesisLabel)


def nonempty(value: object, name: str) -> None:
    """Reject absent identifiers/text without inventing an identifier grammar."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")


def _check_json(value: object) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _check_json(item)
        return
    if isinstance(value, Mapping) and all(isinstance(key, str) for key in value):
        for item in value.values():
            _check_json(item)
        return
    raise ValueError("injected parameters must contain finite JSON values")


def freeze_json(value: object) -> object:
    """Snapshot JSON-compatible input recursively, including nested arrays."""
    _check_json(value)
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze_json(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze_json(item) for item in value)
    return value


def thaw_json(value: object) -> object:
    """Return a detached mutable JSON representation of an immutable snapshot."""
    if isinstance(value, Mapping):
        return {key: thaw_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [thaw_json(item) for item in value]
    return value


def json_bytes(value: Mapping[str, object]) -> bytes:
    """Use fixed JSON formatting and LF, independent of the operating system."""
    _check_json(value)
    return (json.dumps(thaw_json(value), sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


@dataclass(frozen=True)
class ExpectedHypothesis:
    hypothesis_label: HypothesisLabel
    evidence_level: EvidenceLevel
    exercise_id: str | None = None
    muscle: str | None = None
    value_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.hypothesis_label not in HYPOTHESIS_LABELS:
            raise ValueError("unknown hypothesis label; abstention is not a label")
        if self.evidence_level not in tuple(EvidenceLevel):
            raise ValueError("unknown evidence level")
        object.__setattr__(self, "hypothesis_label", HypothesisLabel(self.hypothesis_label))
        object.__setattr__(self, "evidence_level", EvidenceLevel(self.evidence_level))
        per_exercise = self.hypothesis_label in ("fatigue_accumulation", "stagnant_load_progression")
        if per_exercise != (self.exercise_id is not None):
            raise ValueError("exercise_id is required only for per-exercise hypotheses")
        if self.exercise_id is not None and (self.exercise_id == "unknown" or not re.fullmatch(
            EXERCISE_ID_PATTERN, self.exercise_id
        )):
            raise ValueError("invalid hypothesis exercise_id")
        if (self.hypothesis_label == "insufficient_weekly_volume") != (self.muscle is not None):
            raise ValueError("muscle is required only for insufficient_weekly_volume")
        if self.muscle is not None:
            from src.exercises.loader import Muscle
            Muscle(self.muscle)
        if self.evidence_level == "insufficient" and self.hypothesis_label not in HYPOTHESIS_LABELS[:3]:
            raise ValueError("D12 never assigns insufficient to this label")
        if not isinstance(self.value_ids, tuple) or len(set(self.value_ids)) != len(self.value_ids) or any(
            not isinstance(v, str) or not re.fullmatch(VALUE_ID_PATTERN, v) for v in self.value_ids
        ):
            raise ValueError("value_ids must be unique public-contract identifiers")

    @property
    def key(self) -> tuple[str, str | None, str | None]:
        return self.hypothesis_label, self.exercise_id, self.muscle

    def to_dict(self) -> dict[str, object]:
        return {"hypothesis_label": self.hypothesis_label.value, "evidence_level": self.evidence_level.value,
                "exercise_id": self.exercise_id, "muscle": self.muscle, "value_ids": list(self.value_ids)}


@dataclass(frozen=True)
class Abstention:
    abstain: str
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.abstain not in ("full", "partial", "none"):
            raise ValueError("abstain must be full, partial or none")
        if not isinstance(self.reasons, tuple):
            raise ValueError("reasons must be an immutable tuple in sufficiency-check order")
        for reason in self.reasons:
            nonempty(reason, "abstention reason")
        if len(set(self.reasons)) != len(self.reasons):
            raise ValueError("duplicate abstention reason")
        if (self.abstain == "none") != (not self.reasons):
            raise ValueError("none has no reasons; full and partial require reasons")


@dataclass(frozen=True)
class AnalysisResult:
    hypotheses: tuple[ExpectedHypothesis, ...]
    abstention: Abstention

    def __post_init__(self) -> None:
        if not isinstance(self.hypotheses, tuple) or not all(isinstance(h, ExpectedHypothesis) for h in self.hypotheses):
            raise ValueError("hypotheses must be a tuple of ExpectedHypothesis")
        keys = [h.key for h in self.hypotheses]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate (hypothesis_label, exercise_id, muscle)")
        ordered = sorted(self.hypotheses, key=lambda h: (HYPOTHESIS_LABELS.index(h.hypothesis_label),
                                                        h.exercise_id or "", h.muscle or ""))
        if list(self.hypotheses) != ordered:
            raise ValueError("hypotheses must use the canonical D12 label/exercise/muscle order")
        if not isinstance(self.abstention, Abstention):
            raise ValueError("analysis requires D12 abstention")
        if self.abstention.abstain == "full" and self.hypotheses:
            raise ValueError("full abstention must have an empty hypothesis list")

    def to_dict(self) -> dict[str, object]:
        return {"hypotheses": [h.to_dict() for h in self.hypotheses],
                "abstention": {"abstain": self.abstention.abstain, "reasons": list(self.abstention.reasons)}}


@dataclass(frozen=True)
class EvidenceValue:
    """An actual value computed in this simulator run, never an oracle's ID."""

    value_id: str
    name: str
    value: float | int
    exercise_id: str | None = None
    muscle: str | None = None
    unit: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not re.fullmatch(r"[a-z0-9_]+", self.name):
            raise ValueError("invalid evidence value name")
        if not re.fullmatch(rf"v_{re.escape(self.name)}_[0-9]{{4,}}", self.value_id):
            raise ValueError("value_id does not match the actual value name")
        if type(self.value) not in (float, int) or not math.isfinite(self.value):
            raise ValueError("evidence values must be finite numbers")


def validate_references(result: AnalysisResult, values: tuple[EvidenceValue, ...]) -> None:
    by_id = {v.value_id: v for v in values}
    if len(by_id) != len(values):
        raise ValueError("duplicate evidence value_id")
    keys = [(v.name, v.exercise_id, v.muscle) for v in values]
    if len(set(keys)) != len(keys) or any(int(v.value_id.rsplit("_", 1)[1]) != i for i, v in enumerate(values, 1)):
        raise ValueError("evidence inventory must have unique semantic keys and one complete per-run counter")
    for hypothesis in result.hypotheses:
        names = {
            "insufficient_weekly_volume": (f"weekly_sets_mean_{(hypothesis.muscle or '').replace(' ', '_')}",),
            "fatigue_accumulation": ("rpe_drift_slope", "e1rm_slope"),
            "stagnant_load_progression": ("e1rm_slope", "e1rm_sessions"),
            "load_spike": ("acute_chronic_ratio", "acute_load", "chronic_load_weekly"),
            "inconsistent_frequency": ("largest_gap_days",),
            "logging_quality_issue": ("rpe_logged_sets", "window_working_sets"),
            "confounder_present": (),
        }[hypothesis.hypothesis_label]
        actual = []
        for identifier in hypothesis.value_ids:
            if identifier not in by_id:
                raise ValueError("missing evidence reference")
            value = by_id[identifier]
            if value.name not in names or (value.exercise_id, value.muscle) != (
                hypothesis.exercise_id, hypothesis.muscle
            ):
                raise ValueError("invalid evidence name or scope")
            actual.append(value.name)
        # A drift-up/e1RM-error weak fatigue case has only the drift value.
        optional = hypothesis.evidence_level == "insufficient" or (
            hypothesis.hypothesis_label == "fatigue_accumulation" and hypothesis.evidence_level == "weak"
        ) or (hypothesis.hypothesis_label == "logging_quality_issue" and hypothesis.evidence_level == "supported")
        if len(actual) != len(set(actual)) or (not optional and tuple(actual) != names):
            raise ValueError("missing or unordered required evidence references")
        available = tuple(name for name in names if (name, hypothesis.exercise_id, hypothesis.muscle) in keys)
        if optional and hypothesis.hypothesis_label != "logging_quality_issue" and tuple(actual) != available:
            raise ValueError("hypothesis must reference all existing applicable evidence in D12 order")
        if hypothesis.hypothesis_label == "fatigue_accumulation" and hypothesis.evidence_level == "weak" and (
            not actual or actual[0] != "rpe_drift_slope"
        ):
            raise ValueError("weak fatigue requires independently computed drift")
        if hypothesis.hypothesis_label == "logging_quality_issue" and hypothesis.evidence_level == "supported" and actual:
            raise ValueError("ingest flags and human unit corrections have no numerical value IDs")


@dataclass(frozen=True)
class GroundTruth:
    """Validate caller-supplied annotations, not their empirical correctness.

    Causes alone cannot create this record. Evidence and outcomes are required
    inputs from the independent specification workflow. Schema validity alone
    is not P12 detectability. Batch validation binds presence metadata to actual
    observed traps and asserted confounders before calculating quotas.
    """

    scenario_id: str
    analysis: AnalysisResult | None
    gate_outcome: GateOutcome | str
    injected_parameters: Mapping[str, object]
    cluster_id: str
    has_confounder: bool
    has_numeric_trap: bool
    seed: int
    provenance: Mapping[str, object] = field(default_factory=dict)
    values: tuple[EvidenceValue, ...] = ()

    def __post_init__(self) -> None:
        nonempty(self.scenario_id, "scenario_id")
        nonempty(self.cluster_id, "cluster_id")
        for name in ("has_confounder", "has_numeric_trap"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean")
        if self.gate_outcome not in ("green", "yellow", "red", "unreadable"):
            raise ValueError("unknown gate outcome")
        if self.gate_outcome != "unreadable":
            object.__setattr__(self, "gate_outcome", GateOutcome(self.gate_outcome))
        if (self.gate_outcome in ("red", "unreadable")) != (self.analysis is None):
            raise ValueError("red/unreadable gate outcomes have no analysis result; green/yellow require one")
        if not isinstance(self.values, tuple) or not all(isinstance(v, EvidenceValue) for v in self.values):
            raise ValueError("values must be immutable EvidenceValue records")
        if self.analysis is not None:
            validate_references(self.analysis, self.values)
        elif self.values:
            raise ValueError("gate-blocked records cannot carry analysis values")
        if type(self.seed) is not int:
            raise ValueError("seed must be a strict integer")
        if not isinstance(self.provenance, Mapping):
            raise ValueError("provenance must be an object")
        object.__setattr__(self, "provenance", freeze_json(self.provenance))
        if not isinstance(self.injected_parameters, Mapping):
            raise ValueError("injected_parameters must be an object")
        _check_json(self.injected_parameters)
        object.__setattr__(self, "injected_parameters", freeze_json(self.injected_parameters))

    def to_dict(self) -> dict[str, object]:
        return {
            "scenario_id": self.scenario_id,
            "analysis": None if self.analysis is None else self.analysis.to_dict(),
            "gate_outcome": str(self.gate_outcome),
            "injected_parameters": json.loads(json_bytes(self.injected_parameters)),
            "cluster_id": self.cluster_id,
            "has_confounder": self.has_confounder,
            "has_numeric_trap": self.has_numeric_trap,
            "seed": self.seed, "provenance": thaw_json(self.provenance),
            "values": [vars(v) for v in self.values],
        }

    def to_json_bytes(self) -> bytes:
        return json_bytes(self.to_dict())

    @classmethod
    def from_dict(cls, value: dict[str, object]) -> "GroundTruth":
        if not isinstance(value, dict) or set(value) != {item.name for item in fields(cls)}:
            raise ValueError("ground truth has missing or unknown fields")
        data = dict(value)
        try:
            result = data["analysis"]
            if result is not None:
                if set(result) != {"hypotheses", "abstention"} or not isinstance(result["hypotheses"], list):
                    raise ValueError("invalid analysis fields")
                hypotheses = []
                for raw in result["hypotheses"]:
                    if set(raw) != {f.name for f in fields(ExpectedHypothesis)} or not isinstance(raw["value_ids"], list):
                        raise ValueError("invalid hypothesis fields")
                    hypotheses.append(ExpectedHypothesis(**{**raw, "value_ids": tuple(raw["value_ids"])}))
                abstention = result["abstention"]
                if set(abstention) != {"abstain", "reasons"} or not isinstance(abstention["reasons"], list):
                    raise ValueError("invalid abstention fields")
                data["analysis"] = AnalysisResult(tuple(hypotheses), Abstention(abstention["abstain"], tuple(abstention["reasons"])))
            if not isinstance(data["values"], list):
                raise ValueError("values must be an array")
            data["values"] = tuple(EvidenceValue(**v) for v in data["values"])
            return cls(**data)
        except (TypeError, KeyError) as exc:
            raise ValueError("invalid ground truth structure") from exc

    @classmethod
    def from_json_bytes(cls, value: bytes) -> "GroundTruth":
        def unique(pairs):
            result = {}
            for key, item in pairs:
                if key in result:
                    raise ValueError("duplicate ground truth JSON key")
                result[key] = item
            return result
        return cls.from_dict(json.loads(value, object_pairs_hook=unique))
