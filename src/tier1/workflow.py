"""Tier 1 sealed inventories and P12-ready provenance, never a label generator."""

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from importlib.metadata import version
from pathlib import Path
import platform

from .common import WorkflowError, check_files, checkout_commit, decode, digest, encode, inventory, jsonl, jsonl_bytes
from .opengym import CASE_FILES, validate_prepared
from .schema import HumanAnnotation, PlanItem, SourceDeclaration, plan_inventory

ROOT = Path(__file__).resolve().parents[2]
BATCH_FILES = {"planning.jsonl", "source-registry.jsonl", "author-submission.jsonl", "annotations.jsonl", "case-index.json", "pins.json"}


def public_pins() -> dict:
    files = [ROOT / name for name in (
        "docs/indicator-spec.md", "configs/indicators.yaml", "docs/opengym-export-format.md",
        "src/schemas/enums.py", "src/schemas/models.py", "src/schemas/version.py", "src/exercises/loader.py",
        "data/exercises/SOURCE.md", "data/exercises/free-exercise-db.json", "src/sim/opengym.py",
        "scripts/kappa.py", "scripts/tier1.py", "pyproject.toml", "uv.lock",
    )]
    files.extend(sorted((ROOT / "src/annotations").glob("*.py")))
    files.extend(sorted((ROOT / "src/tier1").glob("*.py")))
    return {"contract": "D12/indicator-spec-v1.2", "f2_schema": "v0",
            "preparation_commit": checkout_commit(),
            "public_files_sha256": {path.relative_to(ROOT).as_posix(): digest(path.read_bytes().replace(b"\r\n", b"\n"))
                                    for path in files},
            "runtime": {"python": platform.python_version(), **{name: version(name) for name in ("duckdb", "pydantic", "PyYAML")}}}


def annotations(rows: Sequence[dict], *, public_fixture: bool) -> dict[str, HumanAnnotation]:
    result = {}
    for row in rows:
        label = HumanAnnotation.model_validate(row)
        label.validate_structure(public_fixture=public_fixture)
        if label.scenario_id in result:
            raise WorkflowError("Duplicate human annotation scenario ID")
        result[label.scenario_id] = label
    return result


def counts(labels: Mapping[str, HumanAnnotation], plans: Sequence[PlanItem]) -> dict:
    confounders, traps, hypotheses, gates = Counter(), Counter(), Counter(), Counter()
    abstentions = Counter()
    pending = []
    for identifier, label in labels.items():
        confounders.update(label.coverage.confounders)
        traps.update(label.coverage.numeric_traps)
        gates[label.gate_outcome] += 1
        if label.analysis is not None:
            abstentions[label.analysis["abstention"]["abstain"]] += 1
            hypotheses.update({h["hypothesis_label"] for h in label.analysis["hypotheses"]})
        if label.eligibility_pending:
            pending.append(identifier)
    return {
        "tier": 1, "scenarios": len(labels), "clusters": len({p.cluster_id for p in plans}),
        "cluster_basis": "operator-reported anonymized source lifter, not edited scenario",
        "annotated_abstentions": sum(label.abstaining for label in labels.values()),
        "abstention_counts": dict(abstentions), "gate_counts": dict(gates), "hypothesis_counts": dict(hypotheses),
        "human_reported_confounder_categories": dict(confounders), "human_reported_numeric_trap_categories": dict(traps),
        "eligibility_decision_pending_for": sorted(pending),
        "pending_eligibility_declarations": sorted(key for key, label in labels.items() if label.eligibility.status == "pending"),
        "eligibility_policy": "public #111 question unresolved; metadata declarations do not establish David's approval",
        "coverage_basis": "sealed human annotations, not planning intent; semantic correctness not established by software",
        "category_minima": "no published per-category numerical quotas; presence and category counts reported",
    }


def require_minima(report: dict) -> None:
    shortfalls = {}
    if report["scenarios"] < 60:
        shortfalls["scenarios"] = 60 - report["scenarios"]
    if report["annotated_abstentions"] < 20:
        shortfalls["annotated_abstentions"] = 20 - report["annotated_abstentions"]
    if not report["human_reported_confounder_categories"]:
        shortfalls["confounder_coverage"] = "absent from sealed human annotations"
    if not report["human_reported_numeric_trap_categories"]:
        shortfalls["numeric_trap_coverage"] = "absent from sealed human annotations"
    if shortfalls:
        raise WorkflowError(f"Tier 1 requirements unmet: {shortfalls}")


def validate_inventory(
    plans: Sequence[PlanItem], sources: Sequence[SourceDeclaration], labels: Mapping[str, HumanAnnotation], *,
    public_fixture: bool, complete: bool = True, case_paths: Mapping[str, Path] | None = None,
    rerun_ingest: bool = True,
):
    if set(labels) != {plan.scenario_id for plan in plans}:
        raise WorkflowError("Sealed annotation coverage must exactly match all scenario IDs")
    source_registry = {source.source_log_id: source for source in sources}
    prepared = {}
    commit = checkout_commit()
    duplicate_inputs = defaultdict(list)
    for plan in plans:
        label = labels[plan.scenario_id]
        label.validate_structure(public_fixture=public_fixture)
        if (label.source_log_id, label.cluster_id) != (plan.source_log_id, plan.cluster_id):
            raise WorkflowError("Human annotation must preserve source-log and source-lifter identity")
        if case_paths is None and not plan.prepared_directory:
            raise WorkflowError("Missing prepared scenario artifact")
        path = case_paths[plan.scenario_id] if case_paths is not None else Path(plan.prepared_directory)
        source, recipe, report, files = validate_prepared(path, public_fixture=public_fixture, rerun_ingest=rerun_ingest,
                                                         _commit=commit)
        declared = source_registry[plan.source_log_id]
        if (source.source_log_id, source.cluster_id, source.sha256, recipe.scenario_id) != (
            plan.source_log_id, plan.cluster_id, declared.sha256, plan.scenario_id
        ) or source.to_dict() != declared.to_dict():
            raise WorkflowError("Prepared scenario does not match the pinned source-lifter registry")
        if label.csv_sha256 != report["csv_sha256"]:
            raise WorkflowError("Human label is not bound to the exact scenario CSV")
        if (report["ingestion"]["status"] == "unreadable") != (label.gate_outcome == "unreadable"):
            raise WorkflowError("Supplied unreadable outcome disagrees with actual D5 readability")
        duplicate_inputs[digest(files["scenario.csv"] + files["input.json"])].append(plan.scenario_id)
        prepared[plan.scenario_id] = (report, files)
    report = counts(labels, plans)
    report["duplicate_input_groups_for_human_review"] = [ids for ids in duplicate_inputs.values() if len(ids) > 1]
    report["d5_validation"] = "rerun on every scenario" if rerun_ingest else "sealed report plus deterministic edit replay; not rerun here"
    report["ingestible_scenarios"] = sum(p[0]["ingestion"]["status"] == "ok" for p in prepared.values())
    report["intentional_unreadable_scenarios"] = len(plans) - report["ingestible_scenarios"]
    report["human_semantic_approval_verified"] = False
    report["final_dataset_certified"] = False
    if complete:
        require_minima(report)
    return report, prepared


def case_name(identifier: str) -> str:
    return "case-" + digest(identifier.encode("utf-8"))[:24]


def seal_batch(
    plan_rows: list[dict], sources: Sequence[SourceDeclaration], annotation_rows: list[dict], raw_submission: bytes,
    *, author: str, public_fixture: bool,
) -> dict[str, bytes]:
    plans = plan_inventory(plan_rows, list(sources), complete=True)
    labels = annotations(annotation_rows, public_fixture=public_fixture)
    submitted = annotations(jsonl(raw_submission), public_fixture=public_fixture)
    if {key: value.to_dict() for key, value in labels.items()} != {key: value.to_dict() for key, value in submitted.items()}:
        raise WorkflowError("Author submission must match the supplied annotations before sealing")
    if any(label.annotator != author for label in labels.values()) or not author.strip():
        raise WorkflowError("Original Tier 1 labels must all be supplied by the declared human author")
    report, prepared = validate_inventory(plans, sources, labels, public_fixture=public_fixture)
    files = {
        "planning.jsonl": jsonl_bytes([plan.to_dict() for plan in plans]),
        "source-registry.jsonl": jsonl_bytes([source.to_dict() for source in sources]),
        "author-submission.jsonl": raw_submission,
        "annotations.jsonl": jsonl_bytes([labels[key].to_dict() for key in sorted(labels)]),
        "pins.json": encode(public_pins()),
        "case-index.json": encode({key: case_name(key) for key in sorted(labels)}),
    }
    for identifier, (_, case_files) in prepared.items():
        prefix = "cases/" + case_name(identifier) + "/"
        files.update({prefix + name: content for name, content in case_files.items()})
        path = Path(next(plan.prepared_directory for plan in plans if plan.scenario_id == identifier))
        files[prefix + "case-manifest.json"] = (path / "case-manifest.json").read_bytes()
    files["tier1-batch.json"] = encode({"format": "tier1-sealed-v1", "tier": 1, "author": author,
        "public_synthetic_fixture_only": public_fixture, "report": report,
        "source_authorship_and_consent": "operator-reported; not independently verified by software",
        "independent_second_annotation": "pending for every Tier 1 scenario",
        "p12_freeze": "pending; never performed by this program", "artifact_sha256": inventory(files)})
    return files


def load_batch(directory: Path, *, public_fixture: bool, rerun_ingest: bool = False):
    manifest = decode((directory / "tier1-batch.json").read_bytes())
    if not isinstance(manifest, dict) or manifest.get("format") != "tier1-sealed-v1" or manifest.get("tier") != 1 or manifest.get("public_synthetic_fixture_only") is not public_fixture:
        raise WorkflowError("Not a matching Tier 1 sealed batch")
    hashes = manifest.get("artifact_sha256")
    if not isinstance(hashes, dict) or not BATCH_FILES <= hashes.keys():
        raise WorkflowError("Incomplete Tier 1 batch manifest")
    initial = check_files(directory, {name: hashes[name] for name in BATCH_FILES}, BATCH_FILES)
    sources = [SourceDeclaration.model_validate(row) for row in jsonl(initial["source-registry.jsonl"])]
    plans = plan_inventory(jsonl(initial["planning.jsonl"]), sources, complete=True)
    labels = annotations(jsonl(initial["annotations.jsonl"]), public_fixture=public_fixture)
    submitted = annotations(jsonl(initial["author-submission.jsonl"]), public_fixture=public_fixture)
    if {key: value.to_dict() for key, value in labels.items()} != {key: value.to_dict() for key, value in submitted.items()}:
        raise WorkflowError("Sealed labels differ from the actual author submission")
    index = {plan.scenario_id: case_name(plan.scenario_id) for plan in plans}
    # check_files already checked the complete sealed pins, including runtime bytes.
    # Compare current contract content and commit, never the local runtime versions.
    pinned = decode(initial["pins.json"])
    current = public_pins()
    if not isinstance(pinned, dict) or not isinstance(pinned.get("runtime"), dict) or (
        pinned["runtime"].keys() != current["runtime"].keys()
        or not all(isinstance(v, str) and v.strip() for v in pinned["runtime"].values())
        or pinned != {**current, "runtime": pinned["runtime"]}
        or decode(initial["case-index.json"]) != index
    ):
        raise WorkflowError("Scenario index or public contract pins changed")
    expected = BATCH_FILES | {f"cases/{case}/{name}" for case in index.values() for name in CASE_FILES | {"case-manifest.json"}}
    files = check_files(directory, hashes, expected)
    report, _ = validate_inventory(plans, sources, labels, public_fixture=public_fixture,
                                   case_paths={key: directory / "cases" / value for key, value in index.items()}, rerun_ingest=rerun_ingest)
    if any(label.annotator != manifest["author"] for label in labels.values()):
        raise WorkflowError("Sealed author identity changed")
    comparable_report = {**report, "d5_validation": "rerun on every scenario"}
    if manifest.get("report") != comparable_report or manifest.get("p12_freeze") != "pending; never performed by this program":
        raise WorkflowError("Sealed report changed or does not reproduce the supplied annotations")
    return manifest, plans, sources, labels, files, report
