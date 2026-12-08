"""Public mechanical fixtures only: no human labels, consent or agreement claimed."""

from copy import deepcopy

import pytest

from scripts.tier1 import main
from src.tier1.common import WorkflowError, decode, digest, encode, jsonl_bytes, write_new
from src.tier1.review import accept_review, blind_package, p12_handoff
from src.tier1.workflow import annotations, load_batch, seal_batch, validate_inventory


def second_fixture_rows(coordinator, originals):
    """Schema stand-ins, not a model of actual independent human annotation."""
    by_id = {row["scenario_id"]: row for row in originals}
    result = []
    for alias, identity in coordinator["maps"].items():
        value = deepcopy(by_id[identity["scenario_id"]])
        value.update(scenario_id=alias, source_log_id=identity["blind_source_log_id"],
                     cluster_id=identity["blind_cluster_id"], annotator=coordinator["reviewer"])
        value["coverage"]["rationale"] = "OTHER PUBLIC FIXTURE RATIONALE; NOT AN ANNOTATION"
        # Deliberate structural differences, unrelated to the supplied CSV values.
        if identity["scenario_id"].endswith("000"):
            value["analysis"]["abstention"]["abstain"] = "partial"
        if identity["scenario_id"].endswith("030"):
            value["gate_outcome"] = "yellow"
            value["allowed_exercise_ids"] = ["Barbell_Bench_Press_-_Medium_Grip"]
        result.append(value)
    return result


@pytest.fixture(scope="module")
def public_review(complete_public_batch):
    root, batch, _, _, labels, _ = complete_public_batch
    blind_files = blind_package(batch, reviewer="PUBLIC_FIXTURE_REVIEWER", seed=709, public_fixture=True)
    blind = root / "BLIND-PUBLIC-FIXTURE-ONLY"
    write_new(blind, blind_files, public_fixture=True)
    rows = second_fixture_rows(decode(blind_files["coordinator.json"]), labels)
    files = accept_review(batch, blind, rows, jsonl_bytes(rows), public_fixture=True, descriptive_gate_kappa=True)
    results = root / "REVIEW-PUBLIC-FIXTURE-ONLY"
    write_new(results, files, public_fixture=True)
    return blind, blind_files, rows, results, files


def test_complete_synthetic_inventory_counts_annotations_not_intent(complete_public_batch):
    _, batch, plans, _, _, _ = complete_public_batch
    manifest, parsed, sources, labels, _, report = load_batch(batch, public_fixture=True, rerun_ingest=True)
    assert len(parsed) == len(labels) == report["scenarios"] == 60
    assert report["annotated_abstentions"] == 20
    assert report["abstention_counts"] == {"full": 20, "none": 40}
    assert report["clusters"] == len(sources) == 2
    assert report["ingestible_scenarios"] == 60 and report["intentional_unreadable_scenarios"] == 0
    assert len(report["human_reported_confounder_categories"]) == 3
    assert len(report["human_reported_numeric_trap_categories"]) == 4
    assert not any(row["intended_abstention"] for row in plans)
    assert not report["final_dataset_certified"] and not report["human_semantic_approval_verified"]
    assert manifest["report"] == report


def test_missing_annotations_and_author_submission_rejected(complete_public_batch):
    _, _, plans, sources, rows, _ = complete_public_batch
    with pytest.raises(WorkflowError, match="coverage"):
        seal_batch(plans, sources, rows[:-1], jsonl_bytes(rows[:-1]), author="PUBLIC_FIXTURE_AUTHOR", public_fixture=True)
    with pytest.raises(WorkflowError, match="submission"):
        seal_batch(plans, sources, rows, jsonl_bytes(rows[:-1]), author="PUBLIC_FIXTURE_AUTHOR", public_fixture=True)
    with pytest.raises(WorkflowError, match="Duplicate"):
        annotations([rows[0], rows[0]], public_fixture=True)


def test_sealed_provenance_tampering_and_source_registry_mismatch(complete_public_batch, tmp_path):
    _, _, plan_rows, sources, rows, files = complete_public_batch
    altered = dict(files)
    manifest = decode(altered["tier1-batch.json"])
    manifest["report"]["annotated_abstentions"] = 60
    altered["tier1-batch.json"] = encode(manifest)
    directory = tmp_path / "ALTERED-PUBLIC-MANIFEST"
    write_new(directory, altered, public_fixture=True)
    with pytest.raises(WorkflowError, match="report"):
        load_batch(directory, public_fixture=True)
    altered = dict(files)
    name = next(name for name in altered if name.endswith("scenario.csv"))
    altered[name] += b"\r\n"
    directory = tmp_path / "ALTERED-PUBLIC-CSV"
    write_new(directory, altered, public_fixture=True)
    with pytest.raises(WorkflowError, match="integrity"):
        load_batch(directory, public_fixture=True)
    from src.tier1.schema import plan_inventory
    plans = plan_inventory(plan_rows, sources, complete=True)
    changed_source = sources[0].model_copy(update={"path": "PUBLIC-NOT-THE-PINNED-PATH"})
    with pytest.raises(WorkflowError, match="registry"):
        validate_inventory(plans, [changed_source, sources[1]], annotations(rows, public_fixture=True), public_fixture=True,
                           rerun_ingest=False)


def test_blind_package_strips_author_and_intent_and_preserves_input(complete_public_batch, public_review):
    _, batch, _, _, _, sealed = complete_public_batch
    blind, files, _, _, _ = public_review
    coordinator = decode(files["coordinator.json"])
    index = decode(files["review/review-index.json"])
    assert len(index["cases"]) == 60 and len(coordinator["maps"]) == 60
    assert len({value["blind_cluster_id"] for value in coordinator["maps"].values()}) == 2
    share_bytes = b"".join(data for name, data in files.items() if name.startswith("review/"))
    for secret in (b"intended_hypotheses", b"PUBLIC_FIXTURE_AUTHOR", b"prepared_directory", b"consent_ref",
                   b"public-fixture-case-", b"author_annotation", b"expected_outcome", b"documented_edits"):
        assert secret not in share_bytes
    sealed_index = decode(sealed["case-index.json"])
    for alias, identity in coordinator["maps"].items():
        prefix = "cases/" + sealed_index[identity["scenario_id"]] + "/"
        assert files[f"review/{alias}.csv"] == sealed[prefix + "scenario.csv"]
        context = decode(files[f"review/{alias}.input.json"])
        assert context["input"] == decode(sealed[prefix + "input.json"])
    assert blind_package(batch, reviewer=coordinator["reviewer"], seed=709, public_fixture=True) == files
    assert (blind / "coordinator.json").exists()  # Coordinator must NOT be sent to reviewer.
    with pytest.raises(WorkflowError, match="Distinct"):
        blind_package(batch, reviewer="PUBLIC_FIXTURE_AUTHOR", seed=709, public_fixture=True)


def test_full_second_coverage_and_no_automatic_adjudication(complete_public_batch, public_review):
    _, batch, _, _, _, _ = complete_public_batch
    blind, _, rows, _, files = public_review
    with pytest.raises(WorkflowError, match="every"):
        accept_review(batch, blind, rows[:12], jsonl_bytes(rows[:12]), public_fixture=True)
    duplicate = rows + [rows[0]]
    with pytest.raises(WorkflowError, match="Duplicate"):
        accept_review(batch, blind, duplicate, jsonl_bytes(duplicate), public_fixture=True)
    wrong = deepcopy(rows)
    wrong[0]["cluster_id"] = "public-artificial-independent-cluster"
    with pytest.raises(WorkflowError, match="wrong reviewer/source/CSV"):
        accept_review(batch, blind, wrong, jsonl_bytes(wrong), public_fixture=True)
    report = decode(files["review-result.json"])
    assert report["paired_scenarios"] == 60 and report["disagreement_records"] == 2
    assert report["pending_adjudication_ids"] == ["public-fixture-case-000", "public-fixture-case-030"]
    assert report["optional_descriptive_gate_kappa"]["acceptance_threshold"] is None
    assert not report["human_independence_verified"] and not report["final_dataset_certified"]


def test_blind_artifact_tampering(complete_public_batch, public_review, tmp_path):
    _, batch, _, _, _, _ = complete_public_batch
    _, files, rows, _, _ = public_review
    corrupted = dict(files)
    csv = next(key for key in files if key.endswith(".csv"))
    corrupted[csv] += b"X"
    directory = tmp_path / "ALTERED-PUBLIC-BLIND"
    write_new(directory, corrupted, public_fixture=True)
    with pytest.raises(WorkflowError, match="integrity"):
        accept_review(batch, directory, rows, jsonl_bytes(rows), public_fixture=True)
    extra = {**files, "review/UNAPPROVED-PUBLIC-TEST-METADATA.json": encode({"public_fixture_only": True})}
    directory = tmp_path / "EXTRA-PUBLIC-BLIND-FILE"
    write_new(directory, extra, public_fixture=True)
    with pytest.raises(WorkflowError, match="unapproved files"):
        accept_review(batch, directory, rows, jsonl_bytes(rows), public_fixture=True)


def test_human_final_labels_required_and_adjudication_preserved(complete_public_batch, public_review):
    _, batch, _, _, rows, _ = complete_public_batch
    blind, _, _, results, _ = public_review
    pending = p12_handoff(batch, blind, results, rows, [], public_fixture=True)
    report = decode(pending["P12-HANDOFF.json"])
    assert len(report["unresolved_disagreements"]) == 2 and report["human_adjudication_records"] == 0
    assert not report["freeze_performed"] and not report["tier2_included"]
    assert not report["human_consent_anonymization_and_semantics_verified"]
    decisions = [{"scenario_id": row["scenario_id"], "reviewers": ["PUBLIC_FIXTURE_AUTHOR", "PUBLIC_FIXTURE_REVIEWER"],
                  "decided_at": "2031-02-13", "rationale": "PUBLIC WORKFLOW FIXTURE ONLY", "final_annotation": row}
                 for row in rows if row["scenario_id"] in report["unresolved_disagreements"]]
    finished = p12_handoff(batch, blind, results, rows, decisions, public_fixture=True)
    report = decode(finished["P12-HANDOFF.json"])
    assert report["unresolved_disagreements"] == [] and report["human_adjudication_records"] == 2
    assert report["final_human_annotation_counts"]["annotated_abstentions"] == 20
    assert report["source_lifter_clusters"] == {"public-lifter-0": 30, "public-lifter-1": 30}
    assert not report["final_dataset_certified"]  # No official agreement/human verification has happened.
    assert "pending" in report["agreement_contract"]
    assert "tier1/blind-package/coordinator.json" in finished
    assert len([name for name in finished if name.startswith("tier1/blind-package/review/") and name.endswith(".csv")]) == 60


def test_final_quota_loss_and_external_report_hash_binding(complete_public_batch, public_review):
    _, batch, _, _, rows, sealed = complete_public_batch
    blind, _, _, results, review_files = public_review
    too_few = deepcopy(rows)
    too_few[0]["analysis"]["abstention"] = {"abstain": "none", "reasons": []}
    too_few[0]["reason_checks"] = []
    with pytest.raises(WorkflowError, match="annotated_abstentions"):
        p12_handoff(batch, blind, results, too_few, [], public_fixture=True)
    supplied = {"metric_definition": "PUBLIC-TEST-ONLY, NOT AN APPROVED METRIC", "approval_ref": "PUBLIC-TEST-NO-REAL-APPROVAL",
                "reported_by": "PUBLIC-TEST-ONLY", "results": {"synthetic_test_marker": True},
                "input_hashes": {"author_annotations_sha256": digest(sealed["annotations.jsonl"]),
                                 "reviewer_annotations_sha256": digest(review_files["second-annotations.jsonl"])}}
    supplied["input_hashes"]["author_annotations_sha256"] = "0" * 64
    with pytest.raises(WorkflowError, match="different label files"):
        p12_handoff(batch, blind, results, rows, [], public_fixture=True, agreement_report=encode(supplied))


def test_cli_validates_sealed_batch_and_reports_fixture_status(complete_public_batch, capsys):
    _, batch, _, _, _, _ = complete_public_batch
    assert main(["--public-fixtures", "validate", "--batch", str(batch)]) == 0
    report = decode(capsys.readouterr().out.encode())
    assert report["scenarios"] == 60 and not report["final_dataset_certified"]


def test_unreadable_second_gate_remains_a_disagreement(complete_public_batch, public_review):
    _, batch, _, _, _, _ = complete_public_batch
    blind, _, rows, _, _ = public_review
    changed = deepcopy(rows)
    changed[0].update(gate_outcome="unreadable", analysis=None, values=[], reason_checks=[], allowed_exercise_ids=None)
    files = accept_review(batch, blind, changed, jsonl_bytes(changed), public_fixture=True, descriptive_gate_kappa=True)
    report = decode(files["review-result.json"])
    assert report["optional_descriptive_gate_kappa"]["excluded_unreadable_pairs"] == 1
    assert changed[0]["scenario_id"] in decode((blind / "coordinator.json").read_bytes())["maps"]
    assert b'"gate_outcome":"unreadable"' in files["second-annotations.jsonl"]
    assert report["disagreement_records"] >= 2 and not report["final_dataset_certified"]
