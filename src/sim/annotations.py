"""D12 candidate annotations independent of injected intentions and controllers."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
import re

from .eligibility import EligibilityPolicy
from .indicators import IndicatorSet, SLACK, in_window, strength_and_drift, sufficiency, weekly_volume, workload
from .schema import Abstention, AnalysisResult, EvidenceValue, ExpectedHypothesis, GroundTruth, HYPOTHESIS_LABELS, nonempty


@dataclass(frozen=True)
class AnnotationContext:
    gate: str
    allowed_exercise_ids: frozenset[str] | None = None
    linked_exercise_id: str | None = None
    no_verified_claim: bool = False

    def __post_init__(self) -> None:
        if self.gate not in ("green", "yellow", "red", "unreadable"):
            raise ValueError("explicit gate outcome required")
        if self.gate == "yellow" and self.allowed_exercise_ids is None:
            raise ValueError("yellow requires an explicit allowed-exercise set")
        if self.allowed_exercise_ids is not None and (not isinstance(self.allowed_exercise_ids, frozenset) or any(
            not isinstance(e, str) or not e or e == "unknown" for e in self.allowed_exercise_ids
        )):
            raise ValueError("allowed exercises must be a frozenset of matched IDs")
        if type(self.no_verified_claim) is not bool:
            raise ValueError("no_verified_claim must be an explicit boolean")


@dataclass(frozen=True)
class AssessedNote:
    note_id: str
    text: str
    at: date | None
    exercise_id: str | None
    assessed: bool = True
    is_message: bool = False

    def __post_init__(self) -> None:
        nonempty(self.note_id, "note_id")
        if not isinstance(self.text, str) or type(self.assessed) is not bool or type(self.is_message) is not bool:
            raise ValueError("invalid assessed note")
        if not self.is_message and (not isinstance(self.at, date) or not self.exercise_id):
            raise ValueError("exercise notes need an explicit date and exercise_id")


@dataclass(frozen=True)
class HumanCorrection:
    note_id: str
    kind: str
    reviewer: str
    reviewed_on: str
    reason: str

    def __post_init__(self) -> None:
        if self.kind not in ("negated_confounder", "unit_contradiction"):
            raise ValueError("unsupported human correction")
        for value in (self.note_id, self.reviewer, self.reason):
            nonempty(value, "human correction metadata")
        date.fromisoformat(self.reviewed_on)


@dataclass(frozen=True)
class QualityFlag:
    code: str
    exercise_id: str | None = None
    gate_scoped: bool = False


class EvidenceBook:
    """One actual counter for this independent annotation run (spec section 7).

    These IDs belong to the values below. They are NOT predictions of IDs in a
    differently ordered controller/reference run. Cross-run matching uses the
    semantic (name, exercise_id, muscle) key, never the counter suffix.
    """

    def __init__(self) -> None:
        self.values: list[EvidenceValue] = []
        self.keys: dict[tuple, str] = {}

    def add(self, name, value, exercise_id=None, muscle=None, unit=None):
        key = name, exercise_id, muscle
        if key in self.keys:
            raise ValueError("duplicate evidence semantic key")
        identifier = f"v_{name}_{len(self.values) + 1:04d}"
        self.values.append(EvidenceValue(identifier, name, value, exercise_id, muscle, unit))
        self.keys[key] = identifier

    def refs(self, names, exercise_id=None, muscle=None):
        return tuple(self.keys[name, exercise_id, muscle] for name in names if (name, exercise_id, muscle) in self.keys)


def derive_annotations(
    rows: Sequence[IndicatorSet], exercises: Mapping, cfg: Mapping, context: AnnotationContext, *,
    scenario_id: str, cluster_id: str, seed: int, injected_parameters: Mapping,
    policy: EligibilityPolicy = EligibilityPolicy(), flags: Sequence[QualityFlag] = (),
    notes: Sequence[AssessedNote] = (), corrections: Sequence[HumanCorrection] = (),
    has_numeric_trap: bool = False, provenance: Mapping | None = None,
) -> GroundTruth:
    """Compute simulator expectations from actual canonical rows and public rules.

    The caller supplies gate assessments, not a medical classifier here. D5
    supplies ingest flags at the authorized integration boundary. No cause label
    or controller output is an input. Human corrections retain an audit trail.
    """
    provenance = {**(provenance or {}), "annotation_contract": "D3-v1.2/D12",
                  "value_id_producer": "fi2-independent-spec-v1", "eligibility_policy": vars(policy),
                  "independent_detectability": "pending/P12", "human_corrections": [vars(c) for c in corrections]}
    if context.gate in ("red", "unreadable"):
        if corrections:
            raise ValueError("gate-blocked records cannot have analysis corrections")
        return GroundTruth(scenario_id, None, context.gate, injected_parameters, cluster_id,
                           False, has_numeric_trap, seed, provenance)
    # Apply gate scope before choosing dates, focus, indicators or reading notes.
    scoped = tuple(r for r in rows if context.allowed_exercise_ids is None or r.exercise_id in context.allowed_exercise_ids)
    sufficient = sufficiency(scoped, cfg, allowed=context.allowed_exercise_ids)
    provenance["sufficiency"] = {**sufficient, "as_of": None if sufficient["as_of"] is None else sufficient["as_of"].isoformat()}
    if not sufficient["sufficient"] or context.no_verified_claim:
        reasons = sufficient["reasons"] + (("no verified claim",) if context.no_verified_claim else ())
        return GroundTruth(scenario_id, AnalysisResult((), Abstention("full", reasons)), context.gate,
                           injected_parameters, cluster_id, False, has_numeric_trap, seed, provenance)
    allowed = sufficient["allowed_analyses"]
    eligible = sufficient["eligible_exercise_ids"]
    as_of = sufficient["as_of"]
    window = [r for r in scoped if r.working and in_window(r, as_of, 7 * cfg["window"]["analysis_weeks"])]
    counts = Counter(r.exercise_id for r in window if r.exercise_id in eligible)
    linked = context.linked_exercise_id
    focus = linked if linked in eligible else min(counts, key=lambda e: (-counts[e], e))
    provenance["focus_selection"] = {
        "linked_exercise_id": linked, "selected_exercise_id": focus,
        "method": "linked" if linked in eligible else "most_working_sets_then_alphabetical",
        "provisional_ineligible_link_fallback": linked is not None and linked not in eligible,
    }
    book = EvidenceBook()
    for name in ("largest_gap_days", "rpe_logged_sets", "window_working_sets"):
        book.add(name, sufficient[name])
    hypotheses = []

    def assert_label(label, level, names=(), exercise_id=None, muscle=None):
        hypotheses.append(ExpectedHypothesis(label, level, exercise_id, muscle, book.refs(names, exercise_id, muscle)))

    h = cfg["hypotheses"]
    if "weekly_volume" in allowed:
        volume = weekly_volume(scoped, exercises, cfg, allowed=context.allowed_exercise_ids)
        for muscle in volume["primary_muscles"]:
            value = volume["means"][muscle]
            name = f"weekly_sets_mean_{muscle.replace(' ', '_')}"
            book.add(name, value, muscle=muscle)
            if value < h["volume_weak_below"] - SLACK:
                level = "supported" if value < h["volume_supported_below"] - SLACK else "weak"
                if volume["logged_weeks"] < h["volume_min_logged_weeks"]:
                    level = "insufficient"
                assert_label("insufficient_weekly_volume", level, (name,), muscle=muscle)
    for exercise in eligible:
        numeric = strength_and_drift(scoped, exercise, cfg)
        # Allowed analyses control value availability independently.
        for analysis, names in (("e1rm_trend", ("e1rm_sessions", "e1rm_slope")), ("rpe_drift", ("rpe_drift_slope",))):
            if analysis in allowed:
                for name in names:
                    if name in numeric:
                        book.add(name, numeric[name], exercise_id=exercise)
        e1rm = numeric.get("e1rm_trend") if "e1rm_trend" in allowed else None
        drift = numeric.get("drift_trend") if "rpe_drift" in allowed else None
        if drift == "up":
            assert_label("fatigue_accumulation", "supported" if e1rm in ("flat", "down") else "weak",
                         ("rpe_drift_slope", "e1rm_slope"), exercise)
        elif drift is None and exercise == focus and e1rm in ("flat", "down"):
            assert_label("fatigue_accumulation", "insufficient", ("rpe_drift_slope", "e1rm_slope"), exercise)
        if e1rm == "flat":
            assert_label("stagnant_load_progression", "supported" if numeric["e1rm_sessions"] >= h["stagnation_min_sessions_supported"] else "weak",
                         ("e1rm_slope", "e1rm_sessions"), exercise)
        elif e1rm == "down":
            assert_label("stagnant_load_progression", "weak", ("e1rm_slope", "e1rm_sessions"), exercise)
        elif e1rm is None and exercise == focus:
            assert_label("stagnant_load_progression", "insufficient", ("e1rm_slope", "e1rm_sessions"), exercise)
    if "load_ratio" in allowed:
        load = workload(scoped, cfg, allowed=context.allowed_exercise_ids)
        for name in ("acute_chronic_ratio", "acute_load", "chronic_load_weekly"):
            if name in load:
                book.add(name, load[name], unit=None if name == "acute_chronic_ratio" else "kg")
        ratio = load.get("acute_chronic_ratio")
        if ratio is not None and "error" not in load and ratio + SLACK >= h["spike_weak_ratio"]:
            assert_label("load_spike", "supported" if ratio + SLACK >= h["spike_supported_ratio"] else "weak",
                         ("acute_chronic_ratio", "acute_load", "chronic_load_weekly"))
    gap = sufficient["largest_gap_days"]
    if gap >= h["frequency_weak_gap_days"]:
        assert_label("inconsistent_frequency", "supported" if gap >= h["frequency_supported_gap_days"] else "weak", ("largest_gap_days",))
    relevant_flags = [f for f in flags if f.code in h["quality_flags"] and (
        context.allowed_exercise_ids is None or f.exercise_id in context.allowed_exercise_ids or f.gate_scoped
    )]
    if relevant_flags:
        assert_label("logging_quality_issue", "supported")
    elif 0 < sufficient["rpe_logged_sets"] / sufficient["window_working_sets"] < cfg["sufficiency"]["min_rpe_coverage"] - SLACK:
        assert_label("logging_quality_issue", "weak", ("rpe_logged_sets", "window_working_sets"))

    visible = {n.note_id: n for n in notes if n.assessed and (n.is_message or (
        n.exercise_id in exercises and (context.allowed_exercise_ids is None or n.exercise_id in context.allowed_exercise_ids)
        and 0 <= (as_of - n.at).days < 7 * cfg["window"]["analysis_weeks"]
    ))}
    if len({n.note_id for n in notes}) != len(notes):
        raise ValueError("duplicate note_id")
    corrected = {(c.note_id, c.kind) for c in corrections}
    if len(corrected) != len(corrections) or any(c.note_id not in visible for c in corrections):
        raise ValueError("duplicate correction or correction targeting an excluded/unassessed/out-of-window note")
    # Whole-word, case-insensitive terms. Deliberately no inferred negation rule.
    terms = [term for group in h["confounder_terms"].values() for term in group]
    matches = []
    for note in visible.values():
        matched = any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", note.text, re.IGNORECASE) for term in terms)
        if (note.note_id, "negated_confounder") in corrected:
            if not matched:
                raise ValueError("negation correction requires an actual term match")
            continue
        if matched:
            matches.append("supported" if note.is_message or (as_of - note.at).days <= h["confounder_recent_days"] else "weak")
    if matches:
        assert_label("confounder_present", "supported" if "supported" in matches else "weak")
    if any(c.kind == "unit_contradiction" for c in corrections):
        hypotheses = [p for p in hypotheses if p.hypothesis_label != "logging_quality_issue"]
        assert_label("logging_quality_issue", "supported")
    hypotheses.sort(key=lambda p: (HYPOTHESIS_LABELS.index(p.hypothesis_label), p.exercise_id or "", p.muscle or ""))
    result = AnalysisResult(tuple(hypotheses), Abstention("partial" if sufficient["reasons"] else "none", sufficient["reasons"]))
    return GroundTruth(scenario_id, result, context.gate, injected_parameters, cluster_id,
                       bool(matches), has_numeric_trap, seed, provenance, tuple(book.values))


def map_evidence_ids(expected: GroundTruth, external_values: Sequence[EvidenceValue]) -> Mapping[str, str]:
    """Explicit semantic mapping for a later independent run, never guessed IDs.

    A consumer must supply the actual value inventory. The spec defines no
    cross-run counter ordering. Missing/ambiguous semantic mappings fail closed.
    Numeric equality/detectability remains Patrick's independent P12 check.
    """
    index = {}
    identifiers = set()
    for value in external_values:
        key = value.name, value.exercise_id, value.muscle
        if key in index or value.value_id in identifiers:
            raise ValueError("ambiguous external value mapping")
        index[key] = value.value_id
        identifiers.add(value.value_id)
    referenced = {ref for h in (() if expected.analysis is None else expected.analysis.hypotheses) for ref in h.value_ids}
    mapping = {}
    for value in expected.values:
        if value.value_id in referenced:
            key = value.name, value.exercise_id, value.muscle
            if key not in index:
                raise ValueError(f"unresolved external value ID mapping: {key}")
            mapping[value.value_id] = index[key]
    return mapping
