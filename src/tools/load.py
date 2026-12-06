"""Tool: ``uncoupled_load_analyzer`` (issue F7, plan §5.7).

Acute load = the last 7 days. Chronic load = the 28 days before the acute window (the acute window is not inside it),
expressed as an average weekly load. The ratio is acute / chronic and is always labeled ``"heuristic"``: it describes
load change only. It is not a predictor of anything else, and this tool never produces wording about injury.

Pure and deterministic: no clock, no randomness, no network. ``as_of`` defaults to the date of the last valid set.

Implements section 5 of ``docs/indicator-spec.md`` (``days_before = (as_of - set_date).days``):
- acute:   0 <= days_before < 7        (as_of and the 6 days before it)
- chronic: 7 <= days_before < 7 + 28   (days 7 .. 34); a set at day 35 or later is ignored
- chronic_weekly = chronic_total / (28 / 7)
- history required: first valid set at days_before >= 34 (the log covers the whole chronic window)

Set validity: warm-ups excluded; failed sets (``failed`` or reps == 0) excluded; sets without reps, without weight or
with weight 0 (bodyweight) contribute nothing. An excluded set is counted under its first reason in ``excluded``, but
only inside the two windows (0 <= days_before < 35, spec §1.3); sets before day 34 or after ``as_of`` are ignored, not
counted. Metrics: ``tonnage`` = sum(weight_kg * reps). ``rpe_weighted`` = sum(weight_kg * reps * rpe / 10), over sets
with RPE only; sets without RPE are excluded and counted. An RPE outside [1, 10] is treated as missing (spec §1.1).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, Protocol

from src.tools.common import (
    Provenance,
    ToolError,
    ToolResult,
    Value,
    ValueIdFactory,
    config_hash,
    load_indicator_config,
)

TOOL_VERSION = "uncoupled_load_analyzer-1.1.0"
Metric = Literal["tonnage", "rpe_weighted"]
RPE_MIN, RPE_MAX = 1.0, 10.0
SLACK = 1e-9  # absolute slack on inclusive bounds (spec §1.6)


def default_config() -> dict[str, Any]:
    """The ``load`` section of ``configs/indicators.yaml`` plus the summary rounding."""
    cfg = load_indicator_config()
    return {**cfg["load"], "summary_decimals": cfg["rounding"]["summary_decimals"]}


class SetRow(Protocol):
    """The fields of a canonical set (D4 ``CanonicalSet``) that this tool reads."""

    set_id: str
    workout_ts: datetime
    exercise_id: str | None
    weight_kg: float | None
    reps: int | None
    rpe: float | None
    set_type: str
    failed: bool


class SetSource(Protocol):
    """Anything that returns the stored sets of a log (the D4 store, or a fake in tests)."""

    def get_sets(self, log_id: str) -> Iterable[SetRow]: ...


class LoadResult(ToolResult):
    """Acute, chronic (weekly average) and ratio values plus a compact summary."""


@dataclass
class _Window:
    total: float
    set_ids: list[str]


def valid_rpe(s: SetRow) -> float | None:
    """The set's RPE, or ``None`` when it is missing or outside [1, 10] (spec §1.1).

    ``CanonicalSet`` accepts 0 <= RPE < 1, so this check is needed even for stored sets.
    """
    if s.rpe is None:
        return None
    rpe = float(s.rpe)
    return rpe if RPE_MIN - SLACK <= rpe <= RPE_MAX + SLACK else None


def _exclusion_reason(s: SetRow, metric: Metric) -> str | None:
    if s.set_type == "warmup":
        return "warmup"
    if s.failed or s.reps == 0:
        return "failed"
    if s.reps is None:
        return "missing_reps"
    if not s.weight_kg:
        return "no_weight"
    if metric == "rpe_weighted" and valid_rpe(s) is None:
        return "no_rpe"
    return None


def _set_load(s: SetRow, metric: Metric, divisor: float) -> float:
    base = float(s.weight_kg) * int(s.reps)  # type: ignore[arg-type]
    return base * valid_rpe(s) / divisor if metric == "rpe_weighted" else base  # type: ignore[operator]


def compute_uncoupled_load(
    sets: Iterable[SetRow],
    metric: Metric = "tonnage",
    as_of: date | None = None,
    config: Mapping[str, Any] | None = None,
    ids: ValueIdFactory | None = None,
    allowed_exercise_ids: Collection[str] | None = None,
) -> LoadResult | ToolError:
    """Compute acute load, chronic weekly load and their heuristic ratio from canonical sets.

    If ``allowed_exercise_ids`` is given (gate output), sets of other or unmatched exercises are excluded.
    """
    cfg = {**default_config(), **(config or {})}
    if metric not in ("tonnage", "rpe_weighted"):
        return ToolError(code="invalid_metric", message=f"metric must be 'tonnage' or 'rpe_weighted', got {metric!r}")
    ids = ids or ValueIdFactory()
    acute_days, chronic_days = int(cfg["acute_days"]), int(cfg["chronic_days"])
    horizon = acute_days + chronic_days

    # Sets after a passed as_of are ignored (spec §1.4); with the default as_of no valid set lies after it.
    rows: list[tuple[SetRow, str | None]] = []
    for s in sets:
        if as_of is not None and s.workout_ts.date() > as_of:
            continue
        reason = _exclusion_reason(s, metric)
        if reason is None and allowed_exercise_ids is not None and s.exercise_id not in allowed_exercise_ids:
            reason = "not_allowed"
        rows.append((s, reason))
    valid = [s for s, reason in rows if reason is None]
    if not valid:
        reasons = sorted({reason for _, reason in rows if reason})
        return ToolError(
            code="no_valid_sets",
            message=f"no valid sets for metric {metric!r}; reasons: {', '.join(reasons) or 'no sets'}",
        )

    as_of = as_of or max(s.workout_ts.date() for s in valid)
    first = min(s.workout_ts.date() for s in valid)
    span_days = (as_of - first).days
    if span_days < horizon - 1:
        return ToolError(
            code="insufficient_history",
            message=(
                f"history covers {span_days + 1} days up to {as_of.isoformat()}; "
                f"{horizon} days are needed ({acute_days} acute + {chronic_days} chronic)"
            ),
        )

    def days_before(s: SetRow) -> int:
        return (as_of - s.workout_ts.date()).days

    acute = _Window(0.0, [])
    chronic = _Window(0.0, [])
    for s in sorted(valid, key=lambda r: (r.workout_ts, r.set_id)):
        if 0 <= days_before(s) < acute_days:
            window = acute
        elif acute_days <= days_before(s) < horizon:
            window = chronic
        else:
            continue
        window.total += _set_load(s, metric, float(cfg["rpe_divisor"]))
        window.set_ids.append(s.set_id)

    # Only the sets this indicator looks at are counted (spec §1.3): days 0 to 34 before as_of.
    excluded: dict[str, int] = {}
    for s, reason in rows:
        if reason and 0 <= days_before(s) < horizon:
            excluded[reason] = excluded.get(reason, 0) + 1

    weeks = chronic_days / 7
    chronic_weekly = chronic.total / weeks
    allowed = None if allowed_exercise_ids is None else sorted(allowed_exercise_ids)
    chash = config_hash({**cfg, "metric": metric, "as_of": as_of.isoformat(), "allowed_exercise_ids": allowed})
    unit = "kg" if metric == "tonnage" else "kg_rpe_weighted"
    per_set = "weight_kg*reps" if metric == "tonnage" else f"weight_kg*reps*rpe/{cfg['rpe_divisor']:g}"

    def prov(formula: str, row_ids: list[str]) -> Provenance:
        return Provenance(formula=formula, input_row_ids=row_ids, tool_version=TOOL_VERSION, config_hash=chash)

    values = [
        Value(
            value_id=ids.new("acute_load"),
            name="acute_load",
            value=acute.total,
            unit=unit,
            provenance=prov(
                f"sum({per_set}) over valid sets with 0 <= days_before(as_of) < {acute_days}", acute.set_ids
            ),
        ),
        Value(
            value_id=ids.new("chronic_load_weekly"),
            name="chronic_load_weekly",
            value=chronic_weekly,
            unit=f"{unit}/week",
            provenance=prov(
                f"sum({per_set}) over valid sets with {acute_days} <= days_before(as_of) < {horizon}, / {weeks:g}",
                chronic.set_ids,
            ),
        ),
    ]
    flags: list[str] = []
    ratio: float | None = None
    if chronic_weekly == 0:
        flags.append("chronic_zero_ratio_undefined")
    else:
        ratio = acute.total / chronic_weekly
        values.append(
            Value(
                value_id=ids.new("acute_chronic_ratio"),
                name="acute_chronic_ratio",
                value=ratio,
                unit=None,
                provenance=prov(
                    "acute_load / chronic_load_weekly (uncoupled, heuristic)", acute.set_ids + chronic.set_ids
                ),
            )
        )
    if excluded.get("no_rpe"):
        flags.append("rpe_missing_on_some_sets")

    d = int(cfg["summary_decimals"])
    summary = {
        "metric": metric,
        "as_of": as_of.isoformat(),
        "acute_window_days": acute_days,
        "chronic_window_days": chronic_days,
        "acute_load": {"value_id": values[0].value_id, "value": round(acute.total, d), "unit": unit},
        "chronic_load_weekly": {
            "value_id": values[1].value_id,
            "value": round(chronic_weekly, d),
            "unit": f"{unit}/week",
        },
        "ratio": None
        if ratio is None
        else {"value_id": values[2].value_id, "value": round(ratio, d), "label": "heuristic"},
        "label": "heuristic",
        "n_sets": {"acute": len(acute.set_ids), "chronic": len(chronic.set_ids)},
        "excluded": dict(sorted(excluded.items())),
        "flags": flags,
    }
    return LoadResult(tool_version=TOOL_VERSION, values=values, summary=summary)


def uncoupled_load_analyzer(
    store: SetSource,
    log_id: str,
    metric: Metric = "tonnage",
    as_of: date | None = None,
    config: Mapping[str, Any] | None = None,
    ids: ValueIdFactory | None = None,
    allowed_exercise_ids: Collection[str] | None = None,
) -> LoadResult | ToolError:
    """Tool entry point: read the log's stored sets and compute the uncoupled acute/chronic load.

    Returns ``LoadResult`` (acute, chronic weekly and ratio as separate ``Value``s with provenance) or a structured
    ``ToolError``: ``insufficient_history``, ``no_valid_sets`` or ``invalid_metric``. When the chronic load is zero,
    the ratio is undefined: it is omitted and flagged ``chronic_zero_ratio_undefined``.
    """
    return compute_uncoupled_load(
        store.get_sets(log_id),
        metric=metric,
        as_of=as_of,
        config=config,
        ids=ids,
        allowed_exercise_ids=allowed_exercise_ids,
    )
