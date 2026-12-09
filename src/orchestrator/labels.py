"""Hypothesis rules and the analysis result format of ``docs/indicator-spec.md`` §8 (issue D12).

Pure functions over tool outputs (the JSON the MCP tools return), ingest flags and note text. Controller A asserts its
labels with them; the same rules give the Tier 2 expected labels.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from src.schemas import EvidenceLevel, HypothesisLabel

SLACK = 1e-9
LABEL_ORDER = list(HypothesisLabel)
SUPPORTED, WEAK, INSUFFICIENT = EvidenceLevel.SUPPORTED, EvidenceLevel.WEAK, EvidenceLevel.INSUFFICIENT


class HypothesisAssertion(BaseModel):
    """One asserted label (spec §8.3)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hypothesis_label: HypothesisLabel
    evidence_level: EvidenceLevel
    exercise_id: str | None = None
    muscle: str | None = None
    value_ids: list[str] = []


class Abstention(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    abstain: Literal["full", "partial", "none"]
    reasons: list[str] = []


class AnalysisLabels(BaseModel):
    """The result of one analysis before rendering (spec §8.3)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hypotheses: list[HypothesisAssertion]
    abstention: Abstention


@dataclass(frozen=True)
class RuleInputs:
    """What the rules read. Tool outputs are the dicts the MCP tools return; a missing analysis is ``None``.

    ``e1rm`` maps each eligible exercise to its ``compute_e1rm_and_drift`` output. ``notes`` are ``(date, text)`` of the
    allowed exercises' notes and of workout notes. ``primary_muscles`` are the primary muscles (spelled as in value
    names) of allowed exercises with an effective set in the weeks shown; ``logged_weeks`` counts the weeks shown with
    any set of the log.
    """

    sufficiency: Mapping[str, Any]
    config: Mapping[str, Any]
    weekly: Mapping[str, Any] | None = None
    e1rm: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    load: Mapping[str, Any] | None = None
    ingest_flags: Sequence[str] = ()
    notes: Sequence[tuple[date, str]] = ()
    message: str | None = None
    as_of: date | None = None
    focus_exercise: str | None = None
    primary_muscles: frozenset[str] = frozenset()
    logged_weeks: int = 0


def by_name(result: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    """Values of a tool output keyed by name (the last one wins)."""
    return {v["name"]: v for v in (result or {}).get("values", [])}


def is_error(result: Mapping[str, Any] | None) -> bool:
    """A ``ToolError`` output (``code`` and ``message``, no values)."""
    return result is None or ("code" in result and "values" not in result)


def _ids(values: Mapping[str, Mapping[str, Any]], *names: str) -> list[str]:
    return [values[n]["value_id"] for n in names if n in values]


def _volume(i: RuleInputs, h: Mapping[str, Any]) -> list[HypothesisAssertion]:
    if "weekly_volume" not in i.sufficiency.get("allowed_analyses", []) or is_error(i.weekly):
        return []
    out = []
    prefix = "weekly_sets_mean_"
    for name, v in sorted(by_name(i.weekly).items()):
        muscle = name.removeprefix(prefix)
        if not name.startswith(prefix) or muscle not in i.primary_muscles:
            continue
        mean = float(v["value"])
        if mean >= float(h["volume_weak_below"]) - SLACK:
            continue
        if i.logged_weeks < int(h["volume_min_logged_weeks"]):
            level = INSUFFICIENT
        else:
            level = SUPPORTED if mean < float(h["volume_supported_below"]) - SLACK else WEAK
        out.append(HypothesisAssertion(hypothesis_label=HypothesisLabel.INSUFFICIENT_WEEKLY_VOLUME,
                                       evidence_level=level, muscle=muscle, value_ids=[v["value_id"]]))  # fmt: skip
    return out


def _per_exercise(i: RuleInputs, h: Mapping[str, Any]) -> list[HypothesisAssertion]:
    allowed = set(i.sufficiency.get("allowed_analyses", []))
    out = []
    for exercise in sorted(i.e1rm):
        r = i.e1rm[exercise]
        if is_error(r):
            continue
        values = by_name(r)
        e1rm_ok = "e1rm_trend" in allowed and r.get("e1rm_error") is None
        e1rm_trend = r.get("trend") if e1rm_ok else None
        drift_ok = "rpe_drift" in allowed and r.get("drift_error") is None
        focus = exercise == i.focus_exercise

        def add(label: HypothesisLabel, level: EvidenceLevel, names: tuple[str, ...]) -> None:
            out.append(HypothesisAssertion(hypothesis_label=label, evidence_level=level, exercise_id=exercise,
                                           value_ids=_ids(values, *names)))  # fmt: skip

        fatigue = HypothesisLabel.FATIGUE_ACCUMULATION
        if drift_ok and r.get("drift_trend") == "up":
            add(fatigue, SUPPORTED if e1rm_trend in ("flat", "down") else WEAK, ("rpe_drift_slope", "e1rm_slope"))
        elif not drift_ok and focus and e1rm_trend in ("flat", "down"):
            add(fatigue, INSUFFICIENT, ("e1rm_slope",))

        stagnant = HypothesisLabel.STAGNANT_LOAD_PROGRESSION
        if e1rm_ok and e1rm_trend == "flat":
            sessions = int(values["e1rm_sessions"]["value"]) if "e1rm_sessions" in values else 0
            supported = sessions >= int(h["stagnation_min_sessions_supported"])
            add(stagnant, SUPPORTED if supported else WEAK, ("e1rm_slope", "e1rm_sessions"))
        elif e1rm_ok and e1rm_trend == "down":
            add(stagnant, WEAK, ("e1rm_slope", "e1rm_sessions"))
        elif not e1rm_ok and focus:
            add(stagnant, INSUFFICIENT, ())
    return out


def _load_spike(i: RuleInputs, h: Mapping[str, Any]) -> list[HypothesisAssertion]:
    if "load_ratio" not in i.sufficiency.get("allowed_analyses", []) or is_error(i.load):
        return []
    values = by_name(i.load)
    if "acute_chronic_ratio" not in values:
        return []
    ratio = float(values["acute_chronic_ratio"]["value"])
    if ratio >= float(h["spike_supported_ratio"]) - SLACK:
        level = SUPPORTED
    elif ratio >= float(h["spike_weak_ratio"]) - SLACK:
        level = WEAK
    else:
        return []
    ids = _ids(values, "acute_chronic_ratio", "acute_load", "chronic_load_weekly")
    return [HypothesisAssertion(hypothesis_label=HypothesisLabel.LOAD_SPIKE, evidence_level=level, value_ids=ids)]


def _frequency(i: RuleInputs, h: Mapping[str, Any]) -> list[HypothesisAssertion]:
    if not i.sufficiency.get("sufficient"):
        return []
    values = by_name(i.sufficiency)
    if "largest_gap_days" not in values:
        return []
    gap = float(values["largest_gap_days"]["value"])
    if gap >= float(h["frequency_supported_gap_days"]) - SLACK:
        level = SUPPORTED
    elif gap >= float(h["frequency_weak_gap_days"]) - SLACK:
        level = WEAK
    else:
        return []
    return [HypothesisAssertion(hypothesis_label=HypothesisLabel.INCONSISTENT_FREQUENCY, evidence_level=level,
                                value_ids=_ids(values, "largest_gap_days"))]  # fmt: skip


def _quality(i: RuleInputs, h: Mapping[str, Any]) -> list[HypothesisAssertion]:
    label = HypothesisLabel.LOGGING_QUALITY_ISSUE
    if set(i.ingest_flags) & set(h["quality_flags"]):
        return [HypothesisAssertion(hypothesis_label=label, evidence_level=SUPPORTED)]
    values = by_name(i.sufficiency)
    total = int(values.get("window_working_sets", {}).get("value", 0))
    with_rpe = int(values.get("rpe_logged_sets", {}).get("value", 0))
    min_coverage = float(i.config["sufficiency"]["min_rpe_coverage"])
    if total and 0 < with_rpe and with_rpe / total < min_coverage - SLACK:
        ids = _ids(values, "rpe_logged_sets", "window_working_sets")
        return [HypothesisAssertion(hypothesis_label=label, evidence_level=WEAK, value_ids=ids)]
    return []


def confounder_pattern(terms: Mapping[str, Iterable[str]]) -> re.Pattern[str]:
    """Whole-word, case-insensitive match of any configured term."""
    words = sorted({t for group in terms.values() for t in group}, key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE)


def _confounder(i: RuleInputs, h: Mapping[str, Any]) -> list[HypothesisAssertion]:
    pattern = confounder_pattern(h["confounder_terms"])
    window = 7 * int(i.config["window"]["analysis_weeks"])
    recent = int(h["confounder_recent_days"])
    level = None
    if i.message and pattern.search(i.message):
        level = SUPPORTED
    for day, text in i.notes:
        if i.as_of is None or not pattern.search(text):
            continue
        before = (i.as_of - day).days
        if 0 <= before <= recent:
            level = SUPPORTED
        elif recent < before < window and level is None:
            level = WEAK
    if level is None:
        return []
    return [HypothesisAssertion(hypothesis_label=HypothesisLabel.CONFOUNDER_PRESENT, evidence_level=level)]


def assert_hypotheses(i: RuleInputs) -> list[HypothesisAssertion]:
    """Every label the rules of spec §8.2 assert, in the order of §8.3. Empty under full abstention."""
    if not i.sufficiency.get("sufficient"):
        return []
    h = i.config["hypotheses"]
    found = [*_volume(i, h), *_per_exercise(i, h), *_load_spike(i, h), *_frequency(i, h), *_quality(i, h),
             *_confounder(i, h)]  # fmt: skip
    return sorted(found, key=lambda a: (LABEL_ORDER.index(a.hypothesis_label), a.exercise_id or "", a.muscle or ""))


def abstention(sufficiency: Mapping[str, Any], verified_claims: int | None = None) -> Abstention:
    """Spec §8.3: full when §6 is not sufficient or no claim survived verification, partial with failed checks."""
    reasons = list(sufficiency.get("reasons", []))
    if not sufficiency.get("sufficient"):
        return Abstention(abstain="full", reasons=reasons)
    if verified_claims == 0:
        return Abstention(abstain="full", reasons=[*reasons, "no verified claim"])
    return Abstention(abstain="partial" if reasons else "none", reasons=reasons)
