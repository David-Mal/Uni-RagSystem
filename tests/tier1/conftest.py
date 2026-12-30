"""Public synthetic fixtures only. Opaque note tokens are not held-out prose.

Annotation objects exercise structural plumbing, not semantic ground truth or
human consent/independence. No expected labels are derived from these CSVs.
"""

from datetime import datetime, timedelta

import pytest

from src.sim.opengym import COLUMNS_21, COLUMNS_26
from src.tier1.common import digest, jsonl_bytes, write_new
from src.tier1.opengym import prepare, serialize
from src.tier1.schema import EditRecipe, HumanAnnotation, SourceDeclaration
from src.tier1.workflow import seal_batch

EXERCISE = "Barbell_Bench_Press_-_Medium_Grip"


def public_csv(variant=26, weight="50"):
    columns = COLUMNS_26 if variant == 26 else COLUMNS_21
    rows = []
    for index in range(6):
        at = datetime(2031, 1, 6, 9) + timedelta(weeks=index)
        row = dict.fromkeys(columns, "")
        row.update(date=at.strftime("%Y-%m-%d"), start_time=at.strftime("%Y-%m-%d %H:%M"),
                   end_time=(at + timedelta(minutes=45)).strftime("%Y-%m-%d %H:%M"),
                   workout="PUBLIC_SYNTHETIC_WORKOUT", exercise="PUBLIC_SYNTHETIC_LIFT", exercise_id="9901",
                   body_part="chest", set="1", set_type="normal", weight=weight, unit="kg", reps="5", rpe="8")
        row["note"] = f'__OPAQUE_PUBLIC_TOKEN_{index}__,"X"\r\n__END__'
        rows.append(row)
    return columns, rows, serialize(columns, rows)


@pytest.fixture
def source_factory(tmp_path):
    def make(index=0, variant=26):
        _, _, data = public_csv(variant, str(50 + index))
        path = tmp_path / f"PUBLIC-SYNTHETIC-SOURCE-{index}-{variant}.csv"
        path.write_bytes(data)
        return SourceDeclaration(source_log_id=f"public-source-{index}", cluster_id=f"public-lifter-{index}",
            path=str(path), sha256=digest(data), source_kind="public-synthetic-fixture",
            authorized=False, anonymized=False, consent_confirmed=False, consent_ref=None, confirmed_by=None, confirmed_at=None,
            exercise_mappings={"PUBLIC_SYNTHETIC_LIFT": EXERCISE})
    return make


@pytest.fixture
def recipe_factory():
    def make(source, scenario_id="public-case", **changes):
        values = {"scenario_id": scenario_id, "source_log_id": source.source_log_id, "author": "PUBLIC_FIXTURE_AUTHOR",
                  "prepared_at": "2031-02-11", "start_date": None, "end_date": None, "edits": [],
                  "message": None, "message_human_written": False, "as_of": None, "bodyweight_kg": None,
                  "validation_expectation": "ingestible"}
        return EditRecipe.model_validate({**values, **changes})
    return make


@pytest.fixture
def label_factory():
    def make(source, csv_sha, scenario_id="public-case", *, abstain="none", **changes):
        analysis = {"hypotheses": [], "abstention": {"abstain": abstain,
                    "reasons": ["PUBLIC SYNTHETIC REASON; no semantic claim"] if abstain != "none" else []}}
        values = {"scenario_id": scenario_id, "source_log_id": source.source_log_id, "cluster_id": source.cluster_id,
                  "csv_sha256": csv_sha, "annotator": "PUBLIC_FIXTURE_AUTHOR", "sealed_at": "2031-02-12",
                  "annotation_origin": "public-synthetic-fixture", "gate_outcome": "green", "analysis": analysis,
                  "values": [], "evidence_origin_ref": None, "reason_checks": ["gap"] if abstain != "none" else [],
                  "allowed_exercise_ids": None, "eligibility": {"status": "pending", "decision_ref": None},
                  "coverage": {"confounders": [], "numeric_traps": [], "rationale": "PUBLIC SCHEMA FIXTURE, NOT A HUMAN ASSESSMENT"},
                  "human_correction_records": []}
        return HumanAnnotation.model_validate({**values, **changes})
    return make


@pytest.fixture(scope="session")
def complete_public_batch(tmp_path_factory):
    """One 60-case in-memory/test-directory inventory, never actual Tier 1 data."""
    from src.tier1.opengym import source_index
    directory = tmp_path_factory.mktemp("PUBLIC-SYNTHETIC-TIER1-ONLY")
    sources = []
    for index in range(2):
        _, _, data = public_csv(26, str(50 + index))
        path = directory / f"PUBLIC-SOURCE-{index}.csv"
        path.write_bytes(data)
        sources.append(SourceDeclaration(source_log_id=f"public-source-{index}", cluster_id=f"public-lifter-{index}",
            path=str(path), sha256=digest(data), source_kind="public-synthetic-fixture", authorized=False,
            anonymized=False, consent_confirmed=False, consent_ref=None, confirmed_by=None, confirmed_at=None,
            exercise_mappings={"PUBLIC_SYNTHETIC_LIFT": EXERCISE}))
    indices = [source_index(s, public_fixture=True, confirmed=False) for s in sources]
    plans, labels = [], []
    for index in range(60):
        source = sources[index % 2]
        identifier = f"public-fixture-case-{index:03d}"
        recipe = EditRecipe.model_validate({"scenario_id": identifier, "source_log_id": source.source_log_id,
            "author": "PUBLIC_FIXTURE_AUTHOR", "prepared_at": "2031-02-11", "start_date": None, "end_date": None,
            "edits": [{"operation": "update", "row_id": 6, "expected_row_sha256": indices[index % 2]["rows"][5]["row_sha256"],
                       "changes": {"weight": str(60 + index)}, "added_row": None, "after_row_id": None,
                       "reason": "PUBLIC MECHANICAL EDIT FIXTURE", "author": "PUBLIC_FIXTURE_AUTHOR", "at": "2031-02-11",
                       "notes_human_written": False}],
            "message": None, "message_human_written": False, "as_of": None, "bodyweight_kg": None, "validation_expectation": "ingestible"})
        prepared = prepare(source, recipe, public_fixture=True, confirmed=False)
        path = directory / f"prepared-{index:03d}"
        write_new(path, prepared, public_fixture=True)
        plans.append({"scenario_id": identifier, "source_log_id": source.source_log_id, "cluster_id": source.cluster_id,
            "intended_hypotheses": [], "intended_abstention": False, "confounders": [], "numeric_traps": [],
            "documented_edits": ["PUBLIC EXPLICIT EDIT FIXTURE"], "author": "PUBLIC_FIXTURE_AUTHOR",
            "preparation_status": "prepared", "annotation_status": "sealed", "review_status": "pending", "prepared_directory": str(path)})
        labels.append({"scenario_id": identifier, "source_log_id": source.source_log_id, "cluster_id": source.cluster_id,
            "csv_sha256": digest(prepared["scenario.csv"]), "annotator": "PUBLIC_FIXTURE_AUTHOR", "sealed_at": "2031-02-12",
            "annotation_origin": "public-synthetic-fixture", "gate_outcome": "green",
            "analysis": {"hypotheses": [], "abstention": {"abstain": "full" if index < 20 else "none",
                         "reasons": ["PUBLIC STRUCTURE-ONLY REASON"] if index < 20 else []}},
            "values": [], "evidence_origin_ref": None, "reason_checks": ["gap"] if index < 20 else [], "allowed_exercise_ids": None,
            "eligibility": {"status": "pending", "decision_ref": None},
            "coverage": {"confounders": ["sleep_loss"] if index == 20 else ["illness"] if index == 21 else ["travel"] if index == 22 else [],
                         "numeric_traps": [("failed_reps", "unit_mix", "duplicate_set", "outlier_rpe")[index - 23]] if 23 <= index < 27 else [],
                         "rationale": "PUBLIC SYNTHETIC METADATA; NOT SEMANTIC OR HUMAN VERIFICATION"},
            "human_correction_records": []})
    # Synthetic D12 shape for independent inventory and correction comparisons.
    sample = labels[31]
    sample["allowed_exercise_ids"] = [EXERCISE, "Barbell_Full_Squat"]
    sample["human_correction_records"] = [{
        "kind": "unit_contradiction", "input_ref": "fixture-row-1", "reviewer": sample["annotator"],
        "at": "2031-02-12", "rationale": "PUBLIC CORRECTION FIXTURE",
    }]
    sample["evidence_origin_ref"] = "PUBLIC-A"
    sample["values"] = [{"name": "weekly_sets_mean_chest", "value_id": "v_weekly_sets_mean_chest_0001",
                         "value": 2.1, "exercise_id": None, "muscle": "chest", "unit": None}]
    sample["analysis"]["hypotheses"] = [{
        "hypothesis_label": "insufficient_weekly_volume", "evidence_level": "supported", "exercise_id": None,
        "muscle": "chest", "value_ids": [sample["values"][0]["value_id"]],
    }]
    submitted = jsonl_bytes(labels)
    files = seal_batch(plans, sources, labels, submitted, author="PUBLIC_FIXTURE_AUTHOR", public_fixture=True)
    batch = directory / "SEALED-PUBLIC-FIXTURE-ONLY"
    write_new(batch, files, public_fixture=True)
    return directory, batch, plans, sources, labels, files
