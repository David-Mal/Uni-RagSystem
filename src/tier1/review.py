"""Full Tier 1 blind review and human adjudication; no official metric invented."""

from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
import random

from scripts.kappa import cohens_kappa  # Existing approved scalar nominal arithmetic only.

from .common import WorkflowError, check_files, decode, digest, encode, inventory, jsonl_bytes, require_separate_paths
from .schema import Adjudication, HumanAnnotation
from .workflow import annotations, case_name, counts, load_batch, validate_inventory


def _alias(seed: int, kind: str, original: str) -> str:
    return kind + "-" + digest(f"{seed}\0{kind}\0{original}".encode("utf-8"))[:24]


REVIEW_FILES = {"reviewer-submission.jsonl", "second-annotations.jsonl", "disagreements.jsonl", "evidence-inventories.jsonl"}


@dataclass(frozen=True)
class BlindPackage:
    shared: dict[str, bytes]
    coordinator: bytes


def blind_package(batch: Path, *, reviewer: str, seed: int, public_fixture: bool) -> BlindPackage:
    manifest, plans, _, _, sealed, _ = load_batch(batch, public_fixture=public_fixture)
    if type(seed) is not int or not reviewer.strip() or reviewer == manifest["author"]:
        raise WorkflowError("Distinct reviewer and private integer re-randomization seed required")
    index = decode(sealed["case-index.json"])
    ordered = sorted(plans, key=lambda plan: plan.scenario_id)
    random.Random(seed).shuffle(ordered)
    mapping, review_index, files = {}, [], {}
    for plan in ordered:
        alias = _alias(seed, "case", plan.scenario_id)
        source_alias = _alias(seed, "source", plan.source_log_id)
        cluster_alias = _alias(seed, "lifter", plan.cluster_id)  # Stable across all derivatives of a lifter.
        prefix = "cases/" + index[plan.scenario_id] + "/"
        csv_data = sealed[prefix + "scenario.csv"]
        raw_input = decode(sealed[prefix + "input.json"])
        if set(raw_input) != {"message", "as_of", "bodyweight_kg", "exercise_mappings"}:
            raise WorkflowError("Blind scenario context contains unapproved fields")
        context = {"scenario_id": alias, "source_log_id": source_alias, "cluster_id": cluster_alias,
                   "csv_sha256": digest(csv_data), "input": raw_input}
        files[f"{alias}.csv"] = csv_data
        files[f"{alias}.input.json"] = encode(context)
        mapping[alias] = {"scenario_id": plan.scenario_id, "source_log_id": plan.source_log_id, "cluster_id": plan.cluster_id,
                          "blind_source_log_id": source_alias, "blind_cluster_id": cluster_alias}
        review_index.append({"scenario_id": alias, "csv": alias + ".csv", "context": alias + ".input.json"})
    files["pins.json"] = sealed["pins.json"]
    files["review-index.json"] = encode({"tier": 1, "format": "tier1-blind-v1", "cases": review_index,
        "public_synthetic_fixture_only": public_fixture,
        "instructions": "Independently supply a human D12 annotation for EVERY scenario; no intended labels supplied."})
    coordinator = encode({"format": "tier1-coordinator-v1", "tier": 1, "reviewer": reviewer, "seed": seed,
        "public_synthetic_fixture_only": public_fixture, "sealed_batch_sha256": digest((batch / "tier1-batch.json").read_bytes()),
        "maps": mapping, "review_sha256": inventory(files),
        "blinding_limit": "metadata stripped; software cannot establish human independence or erase author memory"})
    return BlindPackage(files, coordinator)


def _blind_checked(batch: Path, blind: Path, private: Path, *, public_fixture: bool):
    require_separate_paths(blind, private, batch)
    coordinator = decode((private / "coordinator.json").read_bytes())
    if not isinstance(coordinator, dict) or coordinator.get("format") != "tier1-coordinator-v1" or coordinator.get("tier") != 1 or coordinator.get("public_synthetic_fixture_only") is not public_fixture:
        raise WorkflowError("Not a matching Tier 1 coordinator package")
    if digest((batch / "tier1-batch.json").read_bytes()) != coordinator["sealed_batch_sha256"]:
        raise WorkflowError("Sealed batch changed after blind export")
    rebuilt = blind_package(batch, reviewer=coordinator["reviewer"], seed=coordinator["seed"], public_fixture=public_fixture)
    if (private / "coordinator.json").read_bytes() != rebuilt.coordinator:
        raise WorkflowError("Blind coordinator metadata was altered")
    expected = set(rebuilt.shared)
    if {path.name for path in blind.iterdir()} != expected:
        raise WorkflowError("Blind review folder has missing or unapproved files; share only the exact stripped package")
    if check_files(blind, coordinator["review_sha256"], expected) != rebuilt.shared:
        raise WorkflowError("Blind case/context differs from the exact sealed inputs")
    return coordinator


def _content(label: HumanAnnotation) -> dict:
    analysis = label.analysis
    return {
        "gate_outcome": label.gate_outcome,
        "abstention": None if analysis is None else analysis["abstention"]["abstain"],
        "hypotheses": None if analysis is None else [{key: value for key, value in h.items() if key != "value_ids"} for h in analysis["hypotheses"]],
        "reason_checks": list(label.reason_checks),
        "allowed_exercise_ids": None if label.allowed_exercise_ids is None else sorted(label.allowed_exercise_ids),
        "coverage": {"confounders": sorted(label.coverage.confounders), "numeric_traps": sorted(label.coverage.numeric_traps)},
        "human_correction_records": sorted({(r["kind"], r["input_ref"]) for r in label.human_correction_records}),
    }


def _evidence(label: HumanAnnotation) -> dict:
    return {
        "evidence_origin_ref": label.evidence_origin_ref,
        "values": label.values,
        "hypotheses": None if label.analysis is None else label.analysis["hypotheses"],
    }


def accept_review(
    batch: Path, blind: Path, private: Path, submission_rows: list[dict], raw_submission: bytes, *, public_fixture: bool,
    descriptive_gate_kappa: bool = False,
) -> dict[str, bytes]:
    coordinator = _blind_checked(batch, blind, private, public_fixture=public_fixture)
    _, plans, _, original, _, _ = load_batch(batch, public_fixture=public_fixture)
    received = annotations(submission_rows, public_fixture=public_fixture)
    from .common import jsonl
    submitted = annotations(jsonl(raw_submission), public_fixture=public_fixture)
    if {key: value.to_dict() for key, value in received.items()} != {key: value.to_dict() for key, value in submitted.items()}:
        raise WorkflowError("Second-label submission differs from the supplied records")
    if set(received) != set(coordinator["maps"]):
        raise WorkflowError("Tier 1 requires independent second labels for every scenario, not a 20 percent audit")
    mapped = {}
    disagreements = []
    evidence = []
    for alias, second in received.items():
        identity = coordinator["maps"][alias]
        first = original[identity["scenario_id"]]
        if second.annotator != coordinator["reviewer"] or (second.source_log_id, second.cluster_id, second.csv_sha256) != (
            identity["blind_source_log_id"], identity["blind_cluster_id"], first.csv_sha256
        ):
            raise WorkflowError("Independent annotation is bound to the wrong reviewer/source/CSV")
        second = HumanAnnotation.model_validate({**second.to_dict(), "scenario_id": first.scenario_id,
                                               "source_log_id": first.source_log_id, "cluster_id": first.cluster_id})
        second.validate_structure(public_fixture=public_fixture)
        mapped[first.scenario_id] = second
        a, b = _content(first), _content(second)
        different = [name for name in a if a[name] != b[name]]
        evidence.append({"scenario_id": first.scenario_id, "author": _evidence(first), "reviewer": _evidence(second)})
        if different:
            disagreements.append({"scenario_id": first.scenario_id, "fields": different,
                "author_annotation": first.to_dict(), "reviewer_annotation": second.to_dict(), "adjudication": "pending"})
    files = {"reviewer-submission.jsonl": raw_submission,
             "second-annotations.jsonl": jsonl_bytes([mapped[key].to_dict() for key in sorted(mapped)]),
             "evidence-inventories.jsonl": jsonl_bytes(evidence),
             "disagreements.jsonl": jsonl_bytes(disagreements)}
    report = {"tier": 1, "format": "tier1-review-result-v1", "public_synthetic_fixture_only": public_fixture,
        "paired_scenarios": len(mapped), "missing_second_labels": 0, "required_coverage": "100 percent",
        "disagreement_records": len(disagreements), "pending_adjudication_ids": sorted(d["scenario_id"] for d in disagreements),
        "author_counts": counts(original, plans), "second_annotator_counts": counts(mapped, plans),
        "agreement_convention": "pending owner decision for scoped multilabel hypotheses/evidence; no official score or threshold invented",
        "human_independence_verified": False, "final_dataset_certified": False,
        "sealed_batch_sha256": digest((batch / "tier1-batch.json").read_bytes()),
        "blind_coordinator_sha256": digest((private / "coordinator.json").read_bytes())}
    if descriptive_gate_kappa:
        pairs = [(original[key].gate_outcome, mapped[key].gate_outcome) for key in sorted(mapped)
                 if original[key].gate_outcome != "unreadable" and mapped[key].gate_outcome != "unreadable"]
        report["optional_descriptive_gate_kappa"] = {
            "scope": "paired green/yellow/red only; unreadable pairs excluded and counted; not official full Tier 1 agreement",
            "excluded_unreadable_pairs": len(mapped) - len(pairs), "acceptance_threshold": None,
            "metrics": asdict(cohens_kappa([a for a, _ in pairs], [b for _, b in pairs])) if pairs else None,
        }
    report["artifact_sha256"] = inventory(files)
    files["review-result.json"] = encode(report)
    return files


def _checked_results(batch: Path, blind: Path, private: Path, results: Path, *, public_fixture: bool):
    report = decode((results / "review-result.json").read_bytes())
    if report.get("format") != "tier1-review-result-v1" or report.get("tier") != 1:
        raise WorkflowError("Not Tier 1 review results")
    files = check_files(results, report["artifact_sha256"], REVIEW_FILES)
    from .common import jsonl
    rebuilt = accept_review(batch, blind, private, jsonl(files["reviewer-submission.jsonl"]), files["reviewer-submission.jsonl"],
                            public_fixture=public_fixture, descriptive_gate_kappa="optional_descriptive_gate_kappa" in report)
    if any((results / name).read_bytes() != data for name, data in rebuilt.items()):
        raise WorkflowError("Review results changed or do not reproduce the supplied independent labels")
    return report


def p12_handoff(
    batch: Path, blind: Path, private: Path, results: Path, final_rows: list[dict], adjudication_rows: list[dict], *,
    public_fixture: bool, agreement_report: bytes | None = None,
) -> dict[str, bytes]:
    report = _checked_results(batch, blind, private, results, public_fixture=public_fixture)
    manifest, plans, sources, original, sealed, _ = load_batch(batch, public_fixture=public_fixture, rerun_ingest=True)
    coordinator = _blind_checked(batch, blind, private, public_fixture=public_fixture)
    final = annotations(final_rows, public_fixture=public_fixture)
    if set(final) != set(original):
        raise WorkflowError("P12 requires a complete human-supplied final annotation inventory; none are chosen automatically")
    for identifier, label in final.items():
        first = original[identifier]
        if (label.source_log_id, label.cluster_id, label.csv_sha256) != (first.source_log_id, first.cluster_id, first.csv_sha256):
            raise WorkflowError("Final human label lost its source-lifter/CSV binding")
    changed_after_review = {key for key in final if _content(final[key]) != _content(original[key])}
    adjudications = {}
    for raw in adjudication_rows:
        adjudication = Adjudication.model_validate(raw)
        adjudication.final_annotation.validate_structure(public_fixture=public_fixture)
        key = adjudication.scenario_id
        if key in adjudications or key not in final or set(adjudication.reviewers) != {manifest["author"], coordinator["reviewer"]} or len(adjudication.reviewers) != 2:
            raise WorkflowError("Adjudication needs both named annotators and a unique scenario")
        if adjudication.final_annotation.to_dict() != final[key].to_dict():
            raise WorkflowError("Adjudication record differs from the supplied human final label")
        adjudications[key] = adjudication
    unresolved = sorted((set(report["pending_adjudication_ids"]) | changed_after_review) - set(adjudications))
    final_report, _ = validate_inventory(plans, sources, final, public_fixture=public_fixture,
        case_paths={key: batch / "cases" / case_name(key) for key in final}, rerun_ingest=False)
    final_counts = counts(final, plans)  # Minima rechecked against human finals above.
    files = {"tier1/" + name: data for name, data in sealed.items()}
    files["tier1/tier1-batch.json"] = (batch / "tier1-batch.json").read_bytes()
    files["tier1/final-human-annotations.jsonl"] = jsonl_bytes([final[key].to_dict() for key in sorted(final)])
    files["tier1/human-adjudications.jsonl"] = jsonl_bytes([value.to_dict() for _, value in sorted(adjudications.items())])
    files["tier1/review-result.json"] = (results / "review-result.json").read_bytes()
    for name in sorted(REVIEW_FILES):
        files["tier1/" + name] = (results / name).read_bytes()
    # Keep the alias binding and exact blind input inventory for a reproducible
    # private audit. The complete handoff must never be shared with a blind reviewer.
    files["tier1/private/coordinator.json"] = (private / "coordinator.json").read_bytes()
    for name in coordinator["review_sha256"]:
        files["tier1/blind-package/review/" + name] = (blind / name).read_bytes()
    if agreement_report is not None:
        supplied = decode(agreement_report)
        if not isinstance(supplied, dict) or not {"metric_definition", "approval_ref", "reported_by", "input_hashes", "results"} <= supplied.keys():
            raise WorkflowError("External agreement report needs its actual definition, approval reference and input hashes")
        expected_hashes = {"author_annotations_sha256": digest(sealed["annotations.jsonl"]),
                           "reviewer_annotations_sha256": digest((results / "second-annotations.jsonl").read_bytes())}
        if supplied["input_hashes"] != expected_hashes or any(not isinstance(supplied[key], str) or not supplied[key].strip()
                for key in ("metric_definition", "approval_ref", "reported_by")) or not isinstance(supplied["results"], dict) or not supplied["results"]:
            raise WorkflowError("External agreement report is incomplete or bound to different label files")
        files["tier1/external-agreement-report.json"] = agreement_report
    handoff = {"format": "tier1-p12-handoff-v1", "tier": 1, "public_synthetic_fixture_only": public_fixture,
        "final_human_annotation_counts": final_counts, "full_second_annotation_coverage": True,
        "final_artifact_validation": final_report,
        "source_lifter_clusters": dict(Counter(plan.cluster_id for plan in plans)),
        "unresolved_disagreements": unresolved, "human_adjudication_records": len(adjudications),
        "agreement_contract": "external report supplied; approval and semantics require human verification" if agreement_report else "pending Patrick/P12 agreement convention (#126) and actual measurements",
        "eligibility_decision_pending_for": final_counts["eligibility_decision_pending_for"],
        "human_consent_anonymization_and_semantics_verified": False,
        "tier2_included": False, "final_dataset_certified": False, "freeze_performed": False,
        "required_human_actions": ["verify consent/anonymization and lifter mapping", "resolve all disagreements",
                                   "approve and report actual Tier 1 agreement", "resolve applicable D12 scope decisions",
                                   "P12 Tier 2 work separately", "human golden-logs-v1 tag and FREEZE.md hashes"],
        "artifact_sha256": inventory(files)}
    files["P12-HANDOFF.json"] = encode(handoff)
    return files
