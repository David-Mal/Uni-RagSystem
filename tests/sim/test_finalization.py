"""Final workflow tests use ONLY public synthetic temporary P1 inputs/notes."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

from scripts.generate_tier2 import main
from src.sim.annotations import AnnotationContext
from src.sim.config import DevelopmentConfig
from src.sim.finalization import AnnotationInputs, load_annotation_inputs, prepare_annotated_export, validate_artifacts, validate_written_export
from src.sim.quotas import QuotaError
from src.sim.schema import json_bytes


def prepare_public_fixture(inputs, exercises, **changes):
    config, partition, annotations, bundle = inputs
    arguments = {"n": 150, "seed": 1000, "exercises": exercises, "pool": "golden", "templates": bundle}
    arguments.update(changes)
    return prepare_annotated_export(config, partition, annotations, **arguments)


def test_150_public_synthetic_candidates_all_quotas_d5_and_byte_determinism(finalization_inputs, d12_exercises, tmp_path):
    first = prepare_public_fixture(finalization_inputs, d12_exercises)
    second = prepare_public_fixture(finalization_inputs, d12_exercises)
    assert first.files == second.files
    counts = validate_artifacts(first.files)
    assert counts.total == 150 and min(counts.by_hypothesis.values()) >= 20
    assert counts.abstention >= 30 and counts.confounders >= 20 and counts.numeric_traps >= 20
    records = [json.loads(data) for name, data in first.files.items() if name.endswith(".simulation.json")]
    duplicates = [r for r in records if "duplicate_set" in r["ingestion"]["flags"]]
    assert len(duplicates) == counts.numeric_traps == 30
    assert all(r["scenario"]["expected_annotations"]["provenance"]["numeric_traps"] == ["duplicate_set"]
               for r in duplicates)
    for record in records:
        scenario = record["scenario"]
        analysis = scenario["expected_annotations"]["analysis"]
        labels = {h["hypothesis_label"] for h in analysis["hypotheses"]}
        injected = set(scenario["injected_causes"])
        assert record["cause_diagnostic"]["injected_only"] == sorted(injected - labels)
        assert record["cause_diagnostic"]["candidate_only"] == sorted(labels - injected)
    assert first.summary["canonical_rows"] < first.summary["source_rows"]  # D5 removed intentional duplicate sets.
    assert first.summary["public_synthetic_test_only"] and not first.summary["final_golden_certified"]
    assert first.summary["eligibility"]["status"] == "provisional"
    assert first.summary["independent_detectability"] == "pending/Patrick/P12"
    reports = [r["ingestion"] for r in records]
    assert len(reports) == 150 and all(r["reingestion_sets_added"] == 0 and not r["unmatched_names"] for r in reports)
    print("PUBLIC SYNTHETIC VALIDATION ONLY:", json.dumps({"quotas": counts.to_dict(), "sessions": first.summary["sessions"],
          "source_rows": first.summary["source_rows"], "canonical_rows": first.summary["canonical_rows"],
          "per_label_evidence_counts": dict(first.summary["per_label_evidence_counts"]),
          "abstention_counts": dict(first.summary["abstention_counts"])}, sort_keys=True))
    # Explicit test-only persistence; production write() refuses fixture bundles.
    path = tmp_path / "PUBLIC-SYNTHETIC-TEST-BATCH"
    with pytest.raises(ValueError, match="synthetic fixtures"):
        first.write(path)
    path.mkdir()
    for name, data in first.files.items():
        (path / name).write_bytes(data)
    validate_written_export(path, second)
    (path / "tier2-000000.csv").write_bytes(b"corrupt public fixture")
    with pytest.raises(ValueError, match="recalculated"):
        validate_written_export(path, second)
    for problem in ("missing", "hash", "annotation"):
        files = dict(first.files)
        if problem == "missing":
            del files["tier2-000000.ground-truth.json"]
        elif problem == "hash":
            files["tier2-000000.csv"] += b"corrupt"
        else:
            record = json.loads(files["tier2-000000.ground-truth.json"])
            record["analysis"]["hypotheses"][0]["value_ids"] = ["v_missing_9999"]
            files["tier2-000000.ground-truth.json"] = json_bytes(record)
            manifest = json.loads(files["tier2-batch.json"])
            manifest["artifact_sha256"]["tier2-000000.ground-truth.json"] = hashlib.sha256(files["tier2-000000.ground-truth.json"]).hexdigest()
            files["tier2-batch.json"] = json_bytes(manifest)
        with pytest.raises(ValueError):
            validate_artifacts(files)


def test_incomplete_batch_is_rejected_by_real_annotations_not_pattern_names(finalization_inputs, d12_exercises):
    with pytest.raises(QuotaError) as caught:
        prepare_public_fixture(finalization_inputs, d12_exercises, n=5)
    assert caught.value.shortfalls["total"] == 145
    assert caught.value.counts.total == 5


@pytest.mark.parametrize("changes", ({"seed": 100}, {"seed": True}, {"n": 401}, {"n": 0}, {"templates": None}))
def test_pool_seed_capacity_and_template_preconditions(finalization_inputs, d12_exercises, changes):
    with pytest.raises(ValueError):
        prepare_public_fixture(finalization_inputs, d12_exercises, **changes)


def test_final_certification_blocked_for_provisional_rule_and_fixture_authorship(finalization_inputs, d12_exercises):
    with pytest.raises(ValueError, match="David"):
        prepare_public_fixture(finalization_inputs, d12_exercises, human_operated=True)
    config, partition, annotations, bundle = finalization_inputs
    from src.sim.eligibility import EligibilityPolicy
    declared = replace(annotations, eligibility=EligibilityPolicy(status="confirmed", decision_ref="PUBLIC SYNTHETIC DECISION FIXTURE ONLY"))
    with pytest.raises(ValueError, match="human-written"):
        prepare_annotated_export(config, partition, declared, n=150, seed=1000, exercises=d12_exercises, pool="golden",
                                 templates=bundle, human_operated=True, source_hashes={"public-fixture": "not an approval"})


def test_missing_contexts_and_unrecognized_gate_scope_rejected(finalization_inputs, d12_exercises):
    config, partition, annotations, bundle = finalization_inputs
    for bad in (replace(annotations, contexts={"missing-family": AnnotationContext("green")}),
                replace(annotations, contexts={f.family_id: AnnotationContext("yellow", frozenset({"Not_In_D7"})) for f in config.families})):
        with pytest.raises(ValueError):
            prepare_annotated_export(config, partition, bad, n=1, seed=1000, exercises=d12_exercises, pool="golden", templates=bundle)


def test_development_annotated_export_and_rebuild_cli(tmp_path, development_config_data, partition_data, monkeypatch, capsys):
    import yaml
    config = tmp_path / "public-development.json"
    manifest = tmp_path / "public-partition.yaml"
    annotations = tmp_path / "public-annotations.json"
    # A clean note-free family; annotation checks still report exact final shortfalls.
    development_config_data["families"] = [development_config_data["families"][1]]
    config.write_text(json.dumps(development_config_data), encoding="utf-8")
    manifest.write_text(yaml.safe_dump(partition_data), encoding="utf-8")
    annotations.write_text(json.dumps({
        "eligibility": {"name": "matched-working-window", "status": "provisional", "decision_ref": None},
        "contexts": {"unit-fatigue": {"gate": "green", "allowed_exercise_ids": None, "linked_exercise_id": None}},
    }), encoding="utf-8")
    arguments = ["--development", "--n", "2", "--seed", "100", "--config", str(config), "--partition", str(manifest),
                 "--annotations", str(annotations)]
    out = tmp_path / "public-annotated-development"
    assert main([*arguments, "--out", str(out)]) == 0
    monkeypatch.setattr("scripts.generate_tier2.platform.python_version", lambda: "3.11.99")
    monkeypatch.setattr("scripts.generate_tier2.version", lambda _: "1.2.99")
    assert main([*arguments, "--validate-batch", str(out)]) == 0
    assert "Python=3.11.99 duckdb=1.2.99" in capsys.readouterr().out
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    assert main([*arguments, "--out", str(out)]) == 2
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    summary = json.loads(before["tier2-batch.json"])
    assert "runtime" not in summary
    manifest_path = out / "tier2-batch.json"
    manifest_path.write_bytes(before[manifest_path.name] + b" ")
    assert main([*arguments, "--validate-batch", str(out)]) == 2
    manifest_path.write_bytes(before[manifest_path.name])
    assert summary["pool"] == "dev" and summary["technical_annotations"] == 2
    assert summary["quota_shortfalls"] and not summary["final_golden_certified"]
    # A rewritten sidecar digest alone cannot legitimize a false comparison.
    name = "development-000000.simulation.json"
    sidecar = json.loads(before[name])
    sidecar["cause_diagnostic"]["candidate_only"] = ["invented"]
    altered = json_bytes(sidecar)
    summary["artifact_sha256"][name] = hashlib.sha256(altered).hexdigest()
    with pytest.raises(ValueError, match="cause diagnostic"):
        validate_artifacts({**before, name: altered, manifest_path.name: json_bytes(summary)}, require_quotas=False)
    (out / "development-000000.csv").write_bytes(b"corrupt public fixture")
    assert main([*arguments, "--validate-batch", str(out)]) == 2


def test_strict_annotation_input_contract(tmp_path):
    path = tmp_path / "public-context.json"
    data = {"eligibility": {"name": "matched-working-window", "status": "provisional", "decision_ref": None},
            "contexts": {"public": {"gate": "yellow", "allowed_exercise_ids": ["Public_A"], "linked_exercise_id": None}}}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_annotation_inputs(path).contexts["public"].allowed_exercise_ids == frozenset({"Public_A"})
    data["contexts"]["public"]["allowed_exercise_ids"] = ["Public_A", "Public_A"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_annotation_inputs(path)


def test_rejected_d5_trap_does_not_get_an_expected_hypothesis(finalization_inputs, development_partition, d12_exercises):
    from src.sim.injections import Outlier
    config, _, _, _ = finalization_inputs
    family = replace(config.families[0], injections=(Outlier("load", -1),))
    only = DevelopmentConfig((family,), config.metadata, {family.family_id: "st_dev_unit"}, None)
    with pytest.raises(ValueError, match="D5 rejected"):
        prepare_annotated_export(only, development_partition, AnnotationInputs({family.family_id: AnnotationContext("green")}),
                                 n=1, seed=100, exercises=d12_exercises)


def test_yellow_quality_flag_scope_is_established_by_real_d5(simulation_params, design, export_metadata, tmp_path):
    from src.sim.injections import Outlier, apply_injection
    from src.sim.ingestion import validate_ingestion
    from src.sim.opengym import serialize_opengym
    from src.sim.workouts import generate_workouts
    # Only B has an outlier; the gate permits A. Log-wide free-text flag detail
    # is never parsed to guess scope; actual D5 parsing of the allowed rows is used.
    log = apply_injection(generate_workouts(simulation_params, design, seed=1), Outlier("load", 9000, exercise_index=1))
    a = export_metadata.exercises[0].canonical_exercise_id
    result = validate_ingestion(serialize_opengym(log, export_metadata), export_metadata, "public-scope", allowed=frozenset({a}))
    assert "implausible_weight" in result.report["flags"]
    assert "implausible_weight" not in result.report["gate_scoped_flags"]
    assert not result.flags
    assert not result.numeric_traps


def test_contract_hashes_normalize_only_crlf(tmp_path):
    from src.sim.finalization import contract_hashes

    original = contract_hashes(Path(__file__).resolve().parents[2])
    for name in original:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"first\nsecond\n")
    baseline = contract_hashes(tmp_path)
    for name in original:
        (tmp_path / name).write_bytes(b"first\r\nsecond\r\n")
    assert contract_hashes(tmp_path) == baseline
    key = "configs/indicators.yaml"
    for changed in (b"first\nchanged\n", b"first\nsecond", b"first\rsecond\n"):
        (tmp_path / key).write_bytes(changed)
        assert contract_hashes(tmp_path)[key] != baseline[key]


@pytest.mark.parametrize("reps,failed,kind,expected", [
    (5, False, "normal", ()), (5, False, "failure", ()),
    (0, False, "normal", ("failed_reps",)), (5, True, "normal", ("failed_reps",)),
    (0, True, "normal", ("failed_reps",)),
])
def test_zero_weight_and_explicit_failure_are_distinct(d12_rows, reps, failed, kind, expected):
    from src.sim.ingestion import _numeric_traps

    row = replace(d12_rows(weight=0, reps=reps)[0], failed=failed, set_type=kind)
    assert _numeric_traps([row], [], [{"rpe": ""}]) == expected


def test_d5_keeps_zero_load_without_counting_a_trap(simulation_params, design, export_metadata):
    from src.sim.injections import Outlier, apply_injection
    from src.sim.ingestion import validate_ingestion
    from src.sim.opengym import serialize_opengym
    from src.sim.workouts import generate_workouts

    log = apply_injection(generate_workouts(simulation_params, design, seed=1), Outlier("load", 0))
    result = validate_ingestion(serialize_opengym(log, export_metadata), export_metadata, "public-bodyweight")
    assert any(row.weight_kg == 0 and row.working for row in result.rows)
    assert result.numeric_traps == ()


def test_gate_blocked_diagnostic_does_not_invent_a_label(annotation):
    from src.sim.finalization import _cause_diagnostic

    truth = annotation(analysis=None, gate_outcome="red")
    assert _cause_diagnostic(("load_spike",), truth) == {
        "analysis_status": "gate_blocked", "injected_only": ["load_spike"], "candidate_only": [],
    }
