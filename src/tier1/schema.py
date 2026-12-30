"""Tier 1 human provenance/envelope, using the shared public D12 payload validator."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, StringConstraints, field_validator

from src.annotations.d12 import EXERCISE_LABELS, exercise, validate_gate_result
from src.exercises.loader import exercise_ids
from src.schemas.enums import HypothesisLabel

Text = Annotated[StrictStr, StringConstraints(min_length=1, pattern=r"\S")]
Hash = Annotated[StrictStr, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Origin = Literal["human-manual", "public-synthetic-fixture"]
Confounder = Literal["sleep_loss", "illness", "travel"]
NumericTrap = Literal["failed_reps", "unit_mix", "duplicate_set", "outlier_rpe"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    def to_dict(self):
        return self.model_dump(mode="json")


def iso(value: str) -> str:
    datetime.fromisoformat(value) if "T" in value else date.fromisoformat(value)
    return value


class SourceDeclaration(Record):
    source_log_id: Text
    cluster_id: Text  # Anonymized source LIFTER, shared by every derivative.
    path: Text
    sha256: Hash
    source_kind: Literal["authorized-anonymized-log", "public-synthetic-fixture"]
    authorized: StrictBool
    anonymized: StrictBool
    consent_confirmed: StrictBool
    consent_ref: Text | None
    confirmed_by: Text | None
    confirmed_at: Text | None
    exercise_mappings: dict[Text, Text]

    @field_validator("confirmed_at")
    @classmethod
    def date_valid(cls, value):
        return iso(value) if value is not None else None

    def validate_operator(self, *, public_fixture: bool, confirmed: bool) -> None:
        if public_fixture:
            if self.source_kind != "public-synthetic-fixture":
                raise ValueError("fixture mode cannot read an actual human log declaration")
        elif self.source_kind != "authorized-anonymized-log" or not confirmed or not (
            self.authorized and self.anonymized and self.consent_confirmed and self.consent_ref and self.confirmed_by and self.confirmed_at
        ):
            raise ValueError("operator must confirm authorization, anonymization and actual consent before source access")
        known = frozenset(exercise_ids())
        for value in self.exercise_mappings.values():
            if value != "unknown":
                exercise(value, known, nullable=False)


class PlanItem(Record):
    scenario_id: Text
    source_log_id: Text
    cluster_id: Text
    intended_hypotheses: tuple[HypothesisLabel, ...]
    intended_abstention: StrictBool
    confounders: tuple[Confounder, ...]
    numeric_traps: tuple[NumericTrap, ...]
    documented_edits: tuple[Text, ...]
    author: Text
    preparation_status: Literal["planned", "prepared", "validated"]
    annotation_status: Literal["pending", "sealed"]
    review_status: Literal["pending", "submitted", "adjudicated"]
    prepared_directory: Text | None


class RowEdit(Record):
    operation: Literal["update", "remove", "add"]
    row_id: StrictInt | None
    expected_row_sha256: Hash | None
    changes: dict[StrictStr, StrictStr] | None
    added_row: dict[StrictStr, StrictStr] | None
    after_row_id: StrictInt | None
    reason: Text
    author: Text
    at: Text
    notes_human_written: StrictBool

    @field_validator("at")
    @classmethod
    def date_valid(cls, value):
        return iso(value)


class EditRecipe(Record):
    scenario_id: Text
    source_log_id: Text
    author: Text
    prepared_at: Text
    start_date: Text | None
    end_date: Text | None
    edits: tuple[RowEdit, ...]
    message: StrictStr | None
    message_human_written: StrictBool
    as_of: Text | None
    bodyweight_kg: float | None = Field(allow_inf_nan=False, strict=True)
    validation_expectation: Literal["ingestible", "unreadable"]

    @field_validator("prepared_at")
    @classmethod
    def date_valid(cls, value):
        return iso(value)

    @field_validator("start_date", "end_date", "as_of")
    @classmethod
    def calendar_date(cls, value):
        if value is not None:
            date.fromisoformat(value)
        return value


class Eligibility(Record):
    status: Literal["pending", "confirmed"]
    decision_ref: Text | None


class Coverage(Record):
    confounders: tuple[Confounder, ...]
    numeric_traps: tuple[NumericTrap, ...]
    rationale: Text


class HumanAnnotation(Record):
    scenario_id: Text
    source_log_id: Text
    cluster_id: Text
    csv_sha256: Hash
    annotator: Text
    sealed_at: Text
    annotation_origin: Origin
    gate_outcome: Literal["green", "yellow", "red", "unreadable"]
    analysis: dict | None
    values: tuple[dict, ...]
    evidence_origin_ref: Text | None
    reason_checks: tuple[Text, ...]  # Ordered check codes; D12 reason strings remain untouched.
    allowed_exercise_ids: tuple[Text, ...] | None
    eligibility: Eligibility
    coverage: Coverage  # Human annotated presence, never copied from planning intent.
    human_correction_records: tuple[dict, ...]

    @field_validator("sealed_at")
    @classmethod
    def date_valid(cls, value):
        return iso(value)

    def validate_structure(self, *, public_fixture: bool) -> None:
        expected = "public-synthetic-fixture" if public_fixture else "human-manual"
        if self.annotation_origin != expected:
            raise ValueError("annotation origin does not match the human/explicit fixture workflow")
        known = frozenset(exercise_ids())
        validate_gate_result(self.gate_outcome, self.analysis, self.values, self.reason_checks, known)
        if self.values and not self.evidence_origin_ref:
            raise ValueError("actual supplied evidence inventory requires its provenance reference")
        if self.eligibility.status == "confirmed" and not self.eligibility.decision_ref:
            raise ValueError("confirmed eligibility requires an actual public decision reference")
        if self.gate_outcome == "yellow" and self.allowed_exercise_ids is None:
            raise ValueError("yellow requires explicit allowed exercise scope")
        if self.allowed_exercise_ids is not None:
            if len(set(self.allowed_exercise_ids)) != len(self.allowed_exercise_ids):
                raise ValueError("duplicate allowed exercises")
            for value in self.allowed_exercise_ids:
                exercise(value, known, nullable=False)
            if self.analysis and any(h["exercise_id"] is not None and h["exercise_id"] not in self.allowed_exercise_ids for h in self.analysis["hypotheses"]):
                raise ValueError("hypothesis refers to an excluded exercise")
        for categories in (self.coverage.confounders, self.coverage.numeric_traps):
            if len(set(categories)) != len(categories) or any(not item.strip() for item in categories):
                raise ValueError("invalid human coverage categories")
        for record in self.human_correction_records:
            if set(record) != {"kind", "input_ref", "reviewer", "at", "rationale"} or record["kind"] not in ("negated_confounder", "unit_contradiction"):
                raise ValueError("invalid human correction record")
            if any(not isinstance(value, str) or not value.strip() for value in record.values()):
                raise ValueError("incomplete human correction provenance")
            iso(record["at"])

    @property
    def abstaining(self) -> bool:
        return self.analysis is not None and self.analysis["abstention"]["abstain"] in ("full", "partial")

    @property
    def eligibility_pending(self) -> bool:
        return self.eligibility.status == "pending" and self.analysis is not None and any(
            h["hypothesis_label"] in EXERCISE_LABELS for h in self.analysis["hypotheses"]
        )


class Adjudication(Record):
    scenario_id: Text
    reviewers: tuple[Text, ...]
    decided_at: Text
    rationale: Text
    final_annotation: HumanAnnotation

    @field_validator("decided_at")
    @classmethod
    def date_valid(cls, value):
        return iso(value)


def plan_inventory(rows: list[dict], sources: list[SourceDeclaration], *, complete: bool) -> tuple[PlanItem, ...]:
    registry = {source.source_log_id: source for source in sources}
    if len(registry) != len(sources):
        raise ValueError("duplicate source-log ID")
    clusters_by_hash = {}
    for source in sources:
        if source.sha256 in clusters_by_hash and clusters_by_hash[source.sha256] != source.cluster_id:
            raise ValueError("same source export cannot be assigned artificially independent lifter clusters")
        clusters_by_hash[source.sha256] = source.cluster_id
    plans = tuple(PlanItem.model_validate(row) for row in rows)
    if len({plan.scenario_id for plan in plans}) != len(plans):
        raise ValueError("duplicate scenario ID")
    if complete and len(plans) < 60:
        raise ValueError("Tier 1 requires at least 60 scenarios")
    for plan in plans:
        if plan.source_log_id not in registry or registry[plan.source_log_id].cluster_id != plan.cluster_id:
            raise ValueError("scenario must preserve its declared anonymized source-lifter cluster")
        if len(set(plan.intended_hypotheses)) != len(plan.intended_hypotheses):
            raise ValueError("duplicate planning hypothesis")
        if complete and (plan.preparation_status not in ("prepared", "validated") or plan.annotation_status != "sealed" or not plan.prepared_directory):
            raise ValueError("completed scenario inventory is missing preparation or sealed annotation")
    return plans
