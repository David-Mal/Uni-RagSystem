"""Partitioned, independently annotated exports for a human-operated Tier 2 run.

No final golden data is included here. Technical validation is deliberately
separate from Patrick's detectability check, blind audit and golden freeze.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
from types import MappingProxyType

from src.datagen.partition import Partition

from .annotations import AnnotationContext, derive_annotations
from .config import DevelopmentConfig, _object, _unique_object
from .eligibility import EligibilityPolicy
from .indicators import load_thresholds
from .ingestion import NUMERIC_TRAPS, validate_ingestion
from .opengym import serialize_opengym
from .partitioning import GENERATOR_MODEL
from .quotas import QuotaRequirements, count_quotas, quota_shortfalls, validate_quotas
from .scenarios import simulate_family
from .schema import GroundTruth, freeze_json, json_bytes
from .templates import TemplateBundle, bind_notes

GENERATOR_VERSION = "fi2-d12-v2"


@dataclass(frozen=True)
class AnnotationInputs:
    contexts: Mapping[str, AnnotationContext]
    eligibility: EligibilityPolicy = EligibilityPolicy()

    def __post_init__(self) -> None:
        if not self.contexts or not all(isinstance(k, str) and k and isinstance(v, AnnotationContext) for k, v in self.contexts.items()):
            raise ValueError("explicit annotation context per family required")
        object.__setattr__(self, "contexts", MappingProxyType(dict(self.contexts)))


def load_annotation_inputs(path: Path) -> AnnotationInputs:
    data = _object(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object), {"contexts", "eligibility"})
    policy = EligibilityPolicy(**_object(data["eligibility"], {"name", "status", "decision_ref"}))
    if not isinstance(data["contexts"], dict):
        raise ValueError("contexts must be an object keyed by simulation family ID")
    contexts = {}
    for family, raw in data["contexts"].items():
        item = _object(raw, {"gate", "allowed_exercise_ids", "linked_exercise_id"}, {"no_verified_claim"})
        allowed = item["allowed_exercise_ids"]
        if allowed is not None and (not isinstance(allowed, list) or len(set(allowed)) != len(allowed)):
            raise ValueError("allowed_exercise_ids must be a unique array or null")
        contexts[family] = AnnotationContext(**{**item, "allowed_exercise_ids": None if allowed is None else frozenset(allowed)})
    return AnnotationInputs(contexts, policy)


def contract_hashes(repository_root: Path) -> dict[str, str]:
    """Only public contracts and this implementation; no protected source reads."""
    paths = [repository_root / name for name in (
        "docs/indicator-spec.md", "configs/indicators.yaml", "docs/opengym-export-format.md",
        "data/exercises/free-exercise-db.json", "src/schemas/enums.py", "src/schemas/models.py",
        "src/datagen/partition.py", "scripts/generate_tier2.py",
        "pyproject.toml", "uv.lock",
    )]
    paths.extend(sorted((repository_root / "src/sim").glob("*.py")))
    # Normalize checkout line endings only. Generated files always use raw bytes.
    return {
        p.relative_to(repository_root).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for p in paths
    }


def _cause_diagnostic(injected: tuple[str, ...] | list[str], truth: GroundTruth) -> dict:
    """Compare realized injections with candidate labels only after annotation."""
    causes = set(injected)
    labels = set() if truth.analysis is None else {h.hypothesis_label.value for h in truth.analysis.hypotheses}
    return {
        "injected_only": sorted(causes - labels),
        "candidate_only": sorted(labels - causes),
        "analysis_status": "gate_blocked" if truth.analysis is None else truth.analysis.abstention.abstain,
    }


@dataclass(frozen=True)
class AnnotatedExport:
    files: Mapping[str, bytes]
    summary: Mapping

    def __post_init__(self) -> None:
        if any(Path(name).name != name or name in (".", "..") or not isinstance(data, bytes) for name, data in self.files.items()):
            raise ValueError("artifacts require plain names and bytes")
        object.__setattr__(self, "files", MappingProxyType(dict(self.files)))
        object.__setattr__(self, "summary", freeze_json(self.summary))

    def write(self, directory: Path) -> None:
        target = directory.resolve()
        if "pilot" in (part.lower() for part in target.parts):
            raise ValueError("Tier 2 generation cannot target pilot data")
        if self.summary["pool"] == "dev" and "golden" in (part.lower() for part in target.parts):
            raise ValueError("development artifacts cannot be written to a golden path")
        if self.summary["pool"] == "golden" and not self.summary["human_operated_candidate"]:
            raise ValueError("public synthetic fixtures cannot be exported as a golden batch")
        if self.summary["pool"] == "golden" and ("golden" not in (p.lower() for p in target.parts) or any(
            p.lower() in ("train", "dev") for p in target.parts
        )):
            raise ValueError("golden candidates require a golden output path, outside train/dev")
        validate_artifacts(self.files, require_quotas=self.summary["pool"] == "golden")
        target.mkdir(parents=True, exist_ok=False)
        # A partial OS write is not valid: the manifest is written last and the
        # validator demands its complete inventory. Existing files are never replaced.
        for name, data in sorted(self.files.items(), key=lambda item: (item[0] == "tier2-batch.json", item[0])):
            with (target / name).open("xb") as stream:
                stream.write(data)


def prepare_annotated_export(
    config: DevelopmentConfig, partition: Partition, annotations: AnnotationInputs, *, n: int, seed: int,
    exercises: Mapping, pool: str = "dev", templates: TemplateBundle | None = None,
    human_operated: bool = False, requirements: QuotaRequirements | None = None,
    thresholds: Mapping | None = None, source_hashes: Mapping | None = None,
) -> AnnotatedExport:
    """Prepare everything in memory; no output directory exists on validation failure.

    Pool-aware balanced round-robin preserves family clusters. Quotas are checked
    ONLY after canonical ingestion and independent D12 annotation, never from a
    family name or injected intent. Unsuitable designs fail with exact shortfalls.
    """
    if pool not in ("dev", "golden") or type(n) is not int or n < 1 or type(seed) is not int or type(human_operated) is not bool:
        raise ValueError("valid pool, positive count and strict integer seed required")
    required = QuotaRequirements() if requirements is None else requirements
    if human_operated and (pool != "golden" or required != QuotaRequirements()):
        raise ValueError("human final generation cannot waive official Tier 2 quotas")
    if human_operated:
        annotations.eligibility.require_final_decision()
        if not source_hashes:
            raise ValueError("final generation requires public contract/code hashes")
    if pool == "golden":
        if templates is None:
            raise ValueError("golden generation requires authorized human template input")
        templates.validate(partition, final=human_operated)
    elif templates is not None:
        raise ValueError("dev has no authorized tier2_notes families; private templates cannot enter development")
    families = tuple(sorted(config.families, key=lambda f: f.family_id))
    family_ids = {f.family_id for f in families}
    if not families or len(family_ids) != len(families) or set(annotations.contexts) != family_ids or set(config.template_bindings) != family_ids:
        raise ValueError("families, context keys and P1 template bindings must match exactly")
    if templates is not None and {b.family_id for b in templates.bindings} - family_ids:
        raise ValueError("note binding targets an unknown simulation family")
    config.metadata.validate_canonical_ids(exercises)
    if any(e.canonical_exercise_id == "unknown" for e in config.metadata.exercises):
        raise ValueError("annotated exports require explicit matched D7 identities")
    if config.metadata.workout_note or any(s.note or s.set_note for s in config.metadata.sets.values()):
        raise ValueError("text must use authorized human template bindings")
    if any(f.params.notes_frequency or f.design.note_templates for f in families):
        raise ValueError("integrated notes require explicit human session bindings; core opaque note sampling is not final input")
    personas = sorted(config.persona_ids or partition.members("personas", pool))
    if not personas or len(set(personas)) != len(personas):
        raise ValueError("unique pool personas required")
    lo, hi = partition.seed_range(pool)
    if n > hi - lo + 1:
        raise ValueError("not enough distinct pool seeds for the requested batch")
    partition.assert_in_pool(pool, seed=seed, personas=personas, scenario_templates=list(config.template_bindings.values()))
    known = set(exercises)
    for context in annotations.contexts.values():
        if context.allowed_exercise_ids is not None and not context.allowed_exercise_ids <= known:
            raise ValueError("gate scope contains IDs outside D7")
        if context.linked_exercise_id not in (None, "unknown") and context.linked_exercise_id not in known:
            raise ValueError("linked exercise is not in D7")
    cfg = load_thresholds() if thresholds is None else thresholds
    files, truths, used_families = {}, [], set()
    sessions = source_rows = canonical_rows = 0
    evidence_counts, gates, abstentions = Counter(), Counter(), Counter()
    for index in range(n):
        family = families[index % len(families)]
        case_seed = lo + (seed - lo + index) % (hi - lo + 1)
        identifier = f"{'tier2' if pool == 'golden' else 'development'}-{index:06d}"
        scenario = simulate_family(family, seed=case_seed, scenario_id=identifier)
        context = annotations.contexts[family.family_id]
        metadata, notes, corrections, used = config.metadata, (), (), ()
        if templates is not None:
            metadata, notes, corrections, used = bind_notes(scenario.log, metadata, templates, family.family_id)
            used_families.update(u["family_id"] for u in used)
        phrasing_ids = sorted({u["family_id"] for u in used})
        partition.assert_in_pool(pool, seed=case_seed, personas=personas[index % len(personas)],
                                 scenario_templates=config.template_bindings[family.family_id], phrasing_families=phrasing_ids)
        csv_data = serialize_opengym(scenario.log, metadata)
        ingested = validate_ingestion(csv_data, metadata, identifier, allowed=context.allowed_exercise_ids)
        provenance = {
            "pool": pool, "seed": case_seed, "persona_id": personas[index % len(personas)],
            "scenario_template_id": config.template_bindings[family.family_id], "phrasing_family_ids": phrasing_ids,
            "consumer": "tier2_notes" if phrasing_ids else None, "manifest_version": partition.manifest_version,
            "generator_model": GENERATOR_MODEL, "generator_version": GENERATOR_VERSION,
            "gate_assessment": "operator-supplied; not independently verified", "notes": used,
            "csv_sha256": hashlib.sha256(csv_data).hexdigest(), "numeric_traps": ingested.numeric_traps,
            "source_contract_sha256": dict(source_hashes or {}),
        }
        truth = derive_annotations(
            ingested.rows, exercises, cfg, context, scenario_id=identifier, cluster_id=family.family_id,
            seed=case_seed, injected_parameters=scenario.injected_parameters, policy=annotations.eligibility,
            flags=ingested.flags, notes=notes, corrections=corrections,
            has_numeric_trap=bool(ingested.numeric_traps), provenance=provenance,
        )
        truths.append(truth)
        gates[truth.gate_outcome] += 1
        if truth.analysis is not None:
            abstentions[truth.analysis.abstention.abstain] += 1
            for label, level in {(h.hypothesis_label, h.evidence_level) for h in truth.analysis.hypotheses}:
                evidence_counts[f"{label}/{level}"] += 1
        sessions += len(scenario.log.sessions)
        source_rows += ingested.report["counts"]["rows_read"]
        canonical_rows += len(ingested.rows)
        files[identifier + ".csv"] = csv_data
        files[identifier + ".ground-truth.json"] = truth.to_json_bytes()
        files[identifier + ".simulation.json"] = json_bytes({
            "scenario": replace(scenario, expected_annotations=truth,
                                annotation_specification="indicator-spec v1.2/D12; simulator candidate, not P12 validation").to_dict(),
            "cause_diagnostic": _cause_diagnostic(scenario.injected_causes, truth),
            "ingestion": dict(ingested.report), "context": {
                "gate": context.gate, "allowed_exercise_ids": None if context.allowed_exercise_ids is None else sorted(context.allowed_exercise_ids),
                "linked_exercise_id": context.linked_exercise_id, "no_verified_claim": context.no_verified_claim,
            }, "csv_sha256": provenance["csv_sha256"],
        })
    counts = validate_quotas(truths, required) if pool == "golden" else count_quotas(truths)
    if human_operated and not used_families:
        raise ValueError("human final batch has no bound Tier 2 notes")
    summary = {
        "schema_version": "fi2-d12-v2", "pool": pool, "human_operated_candidate": human_operated,
        "public_synthetic_test_only": pool == "golden" and not human_operated,
        "scenarios": n, "sessions": sessions, "source_rows": source_rows, "canonical_rows": canonical_rows,
        "master_seed": seed, "manifest_version": partition.manifest_version,
        "partition_membership_sha256": hashlib.sha256(json_bytes({
            "pool": pool, "seed_range": partition.seed_range(pool),
            **{section: partition.members(section, pool) for section in ("personas", "scenario_templates", "phrasing_families")},
        })).hexdigest(),
        "generator_model": GENERATOR_MODEL, "generator_version": GENERATOR_VERSION,
        "quotas": counts.to_dict(), "quota_shortfalls": quota_shortfalls(counts, required),
        "quota_requirements": vars(required), "per_label_evidence_counts": dict(sorted(evidence_counts.items())),
        "abstention_counts": dict(sorted(abstentions.items())), "gate_counts": dict(sorted(gates.items())),
        "quota_semantics": "unique scenarios per asserted D12 label (all defined evidence levels); full+partial abstention; gate blocks separate",
        "eligibility": vars(annotations.eligibility), "ingestion_validation": "all CSVs/D5; reingestion idempotent",
        "technical_annotations": n, "final_golden_certified": False,
        "independent_detectability": "pending/Patrick/P12", "blind_audit": "pending/both annotators >=20%",
        "golden_freeze": "pending/P12", "source_contract_sha256": dict(source_hashes or {}),
        "artifact_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
    }
    files["tier2-batch.json"] = json_bytes(summary)
    exported = AnnotatedExport(files, summary)
    validate_artifacts(files, require_quotas=pool == "golden", requirements=required)
    return exported


def validate_artifacts(files: Mapping[str, bytes], *, require_quotas: bool = True, requirements=None):
    """Schema, inventory, integrity, identity, references and quota validation.

    Semantic revalidation additionally rebuilds the batch from the same authorized
    inputs (CLI --validate-batch). A hash alone is never a truth/detectability proof.
    """
    if "tier2-batch.json" not in files:
        raise ValueError("missing complete batch manifest")
    summary = json.loads(files["tier2-batch.json"])
    if summary.get("schema_version") != "fi2-d12-v2" or summary.get("final_golden_certified") is not False:
        raise ValueError("invalid schema version or fabricated final golden certification")
    if set(files) != set(summary["artifact_sha256"]) | {"tier2-batch.json"}:
        raise ValueError("incomplete batch or unexpected artifact")
    for name, digest in summary["artifact_sha256"].items():
        if hashlib.sha256(files[name]).hexdigest() != digest:
            raise ValueError(f"artifact hash mismatch: {name}")
    truths = [GroundTruth.from_json_bytes(data) for name, data in sorted(files.items()) if name.endswith(".ground-truth.json")]
    if len(truths) != summary["scenarios"] or len({t.seed for t in truths}) != len(truths):
        raise ValueError("missing annotations or duplicate scenario seeds")
    for truth in truths:
        expected = {truth.scenario_id + suffix for suffix in (".csv", ".ground-truth.json", ".simulation.json")}
        if not expected <= files.keys() or truth.provenance.get("seed") != truth.seed:
            raise ValueError("scenario identity/provenance mismatch")
        csv_hash = hashlib.sha256(files[truth.scenario_id + ".csv"]).hexdigest()
        if truth.provenance["csv_sha256"] != csv_hash:
            raise ValueError("annotation does not bind to its actual CSV")
        traps = truth.provenance.get("numeric_traps")
        if (not isinstance(traps, tuple) or any(not isinstance(t, str) or t not in NUMERIC_TRAPS for t in traps)
                or truth.has_numeric_trap != bool(traps)):
            raise ValueError("numeric trap lacks observed provenance")
        confounder = truth.analysis is not None and any(h.hypothesis_label == "confounder_present" for h in truth.analysis.hypotheses)
        if truth.has_confounder != confounder:
            raise ValueError("confounder presence does not match the validated label")
        simulation = json.loads(files[truth.scenario_id + ".simulation.json"])
        if simulation["scenario"]["expected_annotations"] != truth.to_dict() or simulation["scenario"]["seed"] != truth.seed:
            raise ValueError("simulation sidecar and D12 ground truth disagree")
        injected = simulation["scenario"].get("injected_causes")
        if not isinstance(injected, list) or not all(isinstance(label, str) for label in injected):
            raise ValueError("invalid injection inventory")
        if simulation.get("cause_diagnostic") != _cause_diagnostic(injected, truth):
            raise ValueError("cause diagnostic disagrees with injections or candidate labels")
    counts = validate_quotas(truths, requirements) if require_quotas else count_quotas(truths)
    if counts.to_dict() != summary["quotas"]:
        raise ValueError("quota summary does not match annotations")
    return counts


def validate_written_export(directory: Path, rebuilt: AnnotatedExport) -> None:
    """Rebuild first, then compare every byte; reject stale inputs/extra files."""
    if not directory.is_dir() or any(not p.is_file() or p.is_symlink() for p in directory.iterdir()):
        raise ValueError("batch must contain only regular artifact files")
    if {p.name for p in directory.iterdir()} != set(rebuilt.files):
        raise ValueError("batch inventory differs from the deterministic rebuild")
    for name, expected in rebuilt.files.items():
        if (directory / name).read_bytes() != expected:
            raise ValueError(f"batch differs from independently recalculated simulator annotations: {name}")
    validate_artifacts(rebuilt.files, require_quotas=rebuilt.summary["pool"] == "golden")
