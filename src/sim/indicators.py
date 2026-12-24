"""Independent simulator calculations from indicator-spec v1.2 sections 1-6.

No production/controller/reference import is permitted in this module. These
calculations establish simulator candidates, not Patrick's P12 validation.
"""

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import math
from pathlib import Path
from statistics import mean

import yaml

from .eligibility import eligible_exercises
from .schema import freeze_json, nonempty

SLACK = 1e-9  # Spec 1.6, not a configurable decision threshold.
ANALYSES = ("e1rm_trend", "rpe_drift", "weekly_volume", "load_ratio")
DEFAULT_THRESHOLDS = Path(__file__).resolve().parents[2] / "configs/indicators.yaml"


def load_thresholds(path: Path = DEFAULT_THRESHOLDS) -> Mapping:
    # Read the authoritative file, never a competing simulator threshold table.
    class UniqueLoader(yaml.SafeLoader):
        pass

    def mapping(loader, node):
        pairs = loader.construct_pairs(node, deep=True)
        if len({key for key, _ in pairs}) != len(pairs):
            raise ValueError("duplicate indicator configuration key")
        return dict(pairs)

    UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    config = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueLoader)
    if not isinstance(config, dict):
        raise ValueError("indicator configuration must be a mapping")
    for section in ("window", "e1rm", "drift", "weekly_sets", "load", "sufficiency", "hypotheses", "rounding"):
        if not isinstance(config.get(section), dict):
            raise ValueError(f"missing indicator configuration section: {section}")
    return freeze_json(config)


@dataclass(frozen=True)
class IndicatorSet:
    set_id: str
    at: datetime
    exercise_id: str | None
    weight_kg: float | None
    reps: int | None
    rpe: float | None
    set_type: str = "normal"
    failed: bool = False
    raw_name: str = ""

    def __post_init__(self) -> None:
        nonempty(self.set_id, "set_id")
        if not isinstance(self.at, datetime) or self.set_type not in ("warmup", "normal", "failure", "drop"):
            raise ValueError("invalid canonical set date/type")
        if type(self.failed) is not bool:
            raise ValueError("failed must be boolean")
        for value in (self.weight_kg, self.rpe):
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError("canonical numeric inputs must be finite")
        if self.reps is not None and (type(self.reps) is not int or self.reps < 0):
            raise ValueError("canonical reps must be nonnegative or missing")

    @property
    def working(self) -> bool:
        return self.set_type != "warmup" and not self.failed and self.reps != 0

    @property
    def valid_rpe(self) -> float | None:
        return self.rpe if self.rpe is not None and 1 <= self.rpe <= 10 else None


def in_window(row: IndicatorSet, as_of: date, days: int) -> bool:
    return 0 <= (as_of - row.at.date()).days < days


def _working_error(row: IndicatorSet) -> str | None:
    return "warmup" if row.set_type == "warmup" else "failed" if row.failed or row.reps == 0 else None


def ols(points: Mapping[date, float]) -> float:
    days = sorted(points)
    if len(days) < 2:
        raise ValueError("OLS requires two distinct dates")
    xs = [(day - days[0]).days / 7 for day in days]
    ys = [points[day] for day in days]
    x_mean, y_mean = mean(xs), mean(ys)
    return sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / sum((x - x_mean) ** 2 for x in xs)


def trend(slope: float, band: float) -> str:
    return "up" if slope > band + SLACK else "down" if slope < -band - SLACK else "flat"


def comparable_sessions(rows: Sequence[IndicatorSet], cfg: Mapping) -> tuple[dict[date, float], float | None, Counter]:
    valid = []
    excluded = Counter()
    for row in rows:
        reason = _working_error(row) or ("no_load" if row.weight_kg is None or row.weight_kg <= 0 else None) or (
            "no_rpe" if row.valid_rpe is None else None
        )
        if reason:
            excluded[reason] += 1
        else:
            valid.append(row)
    if not valid:
        return {}, None, excluded
    groups = Counter(round(row.weight_kg, 2) for row in valid)
    winning = max(groups, key=lambda group: (groups[group], group))
    reference = max(row.weight_kg for row in valid if round(row.weight_kg, 2) == winning)
    per_day = defaultdict(list)
    for row in valid:
        if abs(row.weight_kg - reference) <= cfg["drift"]["load_tolerance"] * reference + SLACK:
            per_day[row.at.date()].append(row.valid_rpe)
    return {day: mean(rpes) for day, rpes in sorted(per_day.items())}, reference, excluded


def strength_and_drift(
    rows: Sequence[IndicatorSet], exercise_id: str, cfg: Mapping, *, as_of: date | None = None,
    bodyweight: float | None = None,
) -> dict:
    if bodyweight is not None and (type(bodyweight) not in (int, float) or not math.isfinite(bodyweight) or bodyweight <= 0):
        return {"error": "invalid_bodyweight"}
    selected = [r for r in rows if r.exercise_id == exercise_id]
    if not exercise_id or exercise_id == "unknown" or not selected:
        return {"e1rm_error": "unknown_exercise", "drift_error": "unknown_exercise"}
    as_of = as_of or max((r.at.date() for r in rows if r.working), default=None)
    window = [r for r in selected if as_of is not None and in_window(r, as_of, 7 * cfg["window"]["analysis_weeks"])]
    series = {"epley": {}, "brzycki": {}, "rpe_adjusted": {}}
    excluded = Counter()
    for row in window:
        reason = _working_error(row) or ("missing_reps" if row.reps is None else None) or (
            "no_load" if row.weight_kg is None or row.weight_kg <= 0 else None
        ) or ("reps_gt_max" if row.reps > cfg["e1rm"]["max_reps"] else None)
        if reason:
            excluded[reason] += 1
            continue
        values = {"epley": row.weight_kg * (1 + row.reps / 30), "brzycki": row.weight_kg * 36 / (37 - row.reps)}
        if row.valid_rpe is not None:
            rtf = row.reps + 10 - row.valid_rpe
            if rtf <= cfg["e1rm"]["max_reps"] + SLACK:
                values["rpe_adjusted"] = row.weight_kg * (1 + rtf / 30)
        for name, value in values.items():
            day = row.at.date()
            series[name][day] = max(series[name].get(day, -math.inf), value)
    epley = series["epley"]
    result = {"series": series, "e1rm_sessions": len(epley), "e1rm_excluded": dict(excluded)}
    if len(epley) < cfg["e1rm"]["min_sessions"]:
        result["e1rm_error"] = "insufficient_sessions"
    else:
        slope = ols(epley)
        result.update(e1rm_slope=slope, e1rm_latest=epley[max(epley)],
                      e1rm_trend=trend(100 * slope / mean(epley.values()), cfg["e1rm"]["flat_pct_per_week"]))
        if bodyweight is not None:
            result["relative_strength"] = result["e1rm_latest"] / bodyweight
    drift, reference, exclusions = comparable_sessions(window, cfg)
    result.update(drift_sessions=len(drift), reference_load=reference, drift_excluded=dict(exclusions))
    if not drift:
        result["drift_error"] = "rpe_missing"
    elif len(drift) < cfg["drift"]["min_sessions"]:
        result["drift_error"] = "insufficient_comparable_sessions"
    else:
        result.update(rpe_drift_slope=ols(drift), drift_trend=trend(ols(drift), cfg["drift"]["flat_per_week"]))
    return result


def sufficiency(rows: Sequence[IndicatorSet], cfg: Mapping, *, allowed: frozenset[str] | None = None) -> dict:
    considered = [r for r in rows if r.working and r.exercise_id not in (None, "unknown") and (
        allowed is None or r.exercise_id in allowed
    )]
    settings = cfg["sufficiency"]
    if not considered:
        return {"as_of": None, "sufficient": False, "allowed_analyses": (), "eligible_exercise_ids": (),
                "reasons": (f"0 matched exercises; at least {settings['min_matched_exercises']} needed; no analysis",),
                "window_working_sets": 0, "rpe_logged_sets": 0, "largest_gap_days": 0}
    as_of = max(r.at.date() for r in considered)
    window = [r for r in considered if in_window(r, as_of, 7 * cfg["window"]["analysis_weeks"])]
    dates = sorted({r.at.date() for r in window})
    gap = max(((b - a).days for a, b in zip(dates, dates[1:])), default=0)
    exercises = eligible_exercises(considered, as_of, 7 * cfg["window"]["analysis_weeks"])
    covered = (as_of - min(r.at.date() for r in considered)).days + 1
    sessions = max((len({r.at.date() for r in window if r.exercise_id == e}) for e in exercises), default=0)
    rpe_count = sum(r.valid_rpe is not None for r in window)
    blocked, reasons = set(), []

    def check(passes: bool, affected: Sequence[str], reason: str) -> None:
        if not passes:
            blocked.update(affected)
            reasons.append(reason)

    check(len(exercises) >= settings["min_matched_exercises"], ANALYSES,
          f"{len(exercises)} matched exercises; at least {settings['min_matched_exercises']} needed; no analysis")
    check(gap <= settings["max_gap_days"], ANALYSES,
          f"Largest training gap {gap} days exceeds {settings['max_gap_days']}; no analysis")
    check(covered >= 7 * settings["min_history_weeks"], ("load_ratio",),
          f"History covers {covered} days; at least {7 * settings['min_history_weeks']} needed; load ratio not assessed")
    check(sessions >= settings["min_sessions_per_exercise"], ("e1rm_trend", "rpe_drift"),
          f"Maximum {sessions} sessions per exercise; at least {settings['min_sessions_per_exercise']} needed; "
          "e1RM trend and RPE drift not assessed")
    coverage_ok = rpe_count / len(window) + SLACK >= settings["min_rpe_coverage"]
    check(coverage_ok, ("rpe_drift",), f"RPE logged on {rpe_count} of {len(window)} working sets; RPE drift not assessed")
    if coverage_ok:
        comparable = max((len(comparable_sessions([r for r in window if r.exercise_id == e], cfg)[0]) for e in exercises), default=0)
        check(comparable >= cfg["drift"]["min_sessions"], ("rpe_drift",),
              f"Maximum {comparable} comparable-load sessions; at least {cfg['drift']['min_sessions']} needed; RPE drift not assessed")
    return {"as_of": as_of, "sufficient": bool(set(ANALYSES) - blocked),
            "allowed_analyses": tuple(a for a in ANALYSES if a not in blocked), "reasons": tuple(reasons),
            "eligible_exercise_ids": exercises, "window_working_sets": len(window), "rpe_logged_sets": rpe_count,
            "largest_gap_days": gap, "covered_days": covered}


def weekly_volume(rows: Sequence[IndicatorSet], exercises: Mapping, cfg: Mapping, *, allowed=None, as_of=None) -> dict:
    if not rows:
        return {"means": {}, "primary_muscles": (), "logged_weeks": 0, "excluded": {}, "table": {}, "trends": {}}
    as_of = as_of or max(r.at.date() for r in rows)
    settings = cfg["weekly_sets"]
    monday = as_of - timedelta(days=as_of.weekday())
    weeks = [monday - timedelta(weeks=i) for i in reversed(range(settings["default_weeks"]))]
    table, excluded, primaries, logged = defaultdict(Counter), Counter(), set(), set()
    for row in rows:
        week = row.at.date() - timedelta(days=row.at.weekday())
        if week not in weeks or row.at.date() > as_of:
            continue
        logged.add(week)  # Any log set, including warmup/failed; gate filtering happened upstream.
        reason = _working_error(row) or ("unknown" if row.exercise_id not in exercises else None) or (
            "not_allowed" if allowed is not None and row.exercise_id not in allowed else None
        ) or ("low_rpe" if row.valid_rpe is not None and row.valid_rpe + SLACK < settings["min_effective_rpe"] else None)
        if reason:
            excluded[reason] += 1
            continue
        exercise = exercises[row.exercise_id]
        primary = {str(m.value if hasattr(m, "value") else m) for m in exercise.primary_muscles}
        secondary = {str(m.value if hasattr(m, "value") else m) for m in exercise.secondary_muscles} - primary
        primaries.update(primary)
        for muscles, weight in ((primary, settings["primary_muscle_weight"]), (secondary, settings["secondary_muscle_weight"])):
            for muscle in sorted(muscles):
                table[muscle][week] += weight
    means = {muscle: round(sum(cells.values()) / len(weeks), cfg["rounding"]["summary_decimals"])
             for muscle, cells in sorted(table.items())}
    trends = {}
    for muscle, cells in table.items():
        used = sorted(cells)
        if as_of.weekday() != 6 and monday in cells and len(used) >= 3:
            used.remove(monday)
        trends[muscle] = trend(cells[used[-1]] - cells[used[0]], settings["trend_flat_band"])
    return {"means": means, "primary_muscles": tuple(sorted(primaries)), "logged_weeks": len(logged),
            "excluded": dict(excluded), "table": dict(table), "trends": trends,
            "no_rpe": any(r.working and r.valid_rpe is None and r.exercise_id in exercises and (
                allowed is None or r.exercise_id in allowed
            ) and r.at.date() <= as_of and r.at.date() - timedelta(days=r.at.weekday()) in weeks for r in rows)}


def workload(rows: Sequence[IndicatorSet], cfg: Mapping, *, allowed=None, metric="tonnage", as_of=None) -> dict:
    if metric not in ("tonnage", "rpe_weighted"):
        return {"error": "invalid_metric"}
    valid = []
    reasons = {}
    for index, row in enumerate(rows):
        reason = _working_error(row) or ("missing_reps" if row.reps is None else None) or (
            "no_weight" if row.weight_kg is None or row.weight_kg <= 0 else None
        ) or ("no_rpe" if metric == "rpe_weighted" and row.valid_rpe is None else None) or (
            "not_allowed" if allowed is not None and row.exercise_id not in allowed else None
        )
        if reason:
            reasons[index] = reason
        else:
            valid.append(row)
    as_of = as_of or max((r.at.date() for r in valid), default=None)
    if as_of is None:
        return {"error": "no_valid_sets"}
    valid = [r for r in valid if r.at.date() <= as_of]
    total_days = cfg["load"]["acute_days"] + cfg["load"]["chronic_days"]
    excluded = Counter(reason for i, reason in reasons.items() if in_window(rows[i], as_of, total_days))
    if not valid:
        return {"error": "no_valid_sets", "excluded": dict(excluded)}
    def load(row):
        return row.weight_kg * row.reps * (row.valid_rpe / cfg["load"]["rpe_divisor"] if metric == "rpe_weighted" else 1)
    acute = sum(load(r) for r in valid if in_window(r, as_of, cfg["load"]["acute_days"]))
    chronic = sum(load(r) for r in valid if cfg["load"]["acute_days"] <= (as_of - r.at.date()).days < total_days)
    weekly = chronic / (cfg["load"]["chronic_days"] / 7)
    result = {"acute_load": acute, "chronic_load_weekly": weekly, "excluded": dict(excluded), "heuristic": True}
    if (as_of - min(r.at.date() for r in valid)).days < total_days - 1:
        result["error"] = "insufficient_history"
    elif weekly == 0:
        result["flag"] = "chronic_zero_ratio_undefined"
    else:
        result["acute_chronic_ratio"] = acute / weekly
    return result
