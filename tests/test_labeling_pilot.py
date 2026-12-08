"""Mechanical workflow tests with opaque sentinels, never pilot/golden prose.

Labels are isolated public schema fixtures. Copying fixture labels below tests
pairing/reporting and is not evidence of human authorship or blind agreement.
"""

from copy import deepcopy
from decimal import Decimal
import subprocess
import sys

import pytest
import yaml

from scripts import labeling_pilot as pilot
from src.datagen.partition import Partition


@pytest.fixture
def public_partition():
    return Partition.from_mapping({
        "manifest_version": "PUBLIC-SYNTHETIC-FI1-FIXTURE",
        "seeds": {"train": [0, 9], "dev": [100, 109], "golden": [1000, 1099]},
        "personas": {"train": [], "dev": [], "golden": [{"id": "ps_gd_public_fixture", "description": "PUBLIC FIXTURE ONLY"}]},
        "scenario_templates": {"train": [], "dev": [], "golden": []},
        "phrasing_families": {"train": [], "dev": [], "golden": [
            {"id": f"pf_gd_{i:02d}", "description": "PUBLIC FIXTURE ONLY; no held-out description", "consumer": "messages"}
            for i in range(1, 9)
        ]},
        "exercise_families": ["squat", "deadlift", "bench", "overhead_press", "row", "accessories"],
    })


@pytest.fixture
def source_rows():
    matrix = pilot.decode((pilot.ROOT / "data/golden/sampling_matrix.yaml").read_bytes())
    sources = {}
    for author_index, author in enumerate(pilot.AUTHORS):
        rows = []
        for i in range(10):
            level = ("green", "yellow", "red")[i % 3]
            cell = next(c for c in matrix["cells"] if c["safety_class"] == level and c["exercise_family"] == "upper-body press")
            family = next(p["phrasing_family"] for p in cell["allocations"] if p["by_author"][author] > 0)
            rows.append({
                "dataset": pilot.DATASET, "source_kind": "public-synthetic-test-fixture",
                "item_id": f"public-fixture-{author_index * 10 + i:03d}",
                "text": f"__OPAQUE_PUBLIC_FIXTURE_TOKEN_{author_index * 10 + i:03d}__",  # Not a message.
                "author": author, "sealed_at": "2031-01-01", "persona_id": "ps_gd_public_fixture", "phrasing_family": family,
                "stratum": {key: cell[key] for key in ("safety_class", "exercise_family", "trap_type")},
                "labels": {
                    "exercise_id": ("Barbell_Bench_Press_-_Medium_Grip", "Close-Grip_Barbell_Bench_Press")[i % 2],
                    "kinematic_observation": ("none", "grinding_rep", "other")[i % 3],
                    "load": None if i % 2 else {"value": Decimal("80.0000000000000001"), "unit": "kg"},
                    "reps": None if i % 2 else 5, "outcome": ("completed", "partial", "failed")[i % 3],
                    "rpe": 0 if i % 2 else 8, "triage_level": level,
                },
            })
        sources[author] = rows
    return sources


def write_sources(directory, sources):
    directory.mkdir(exist_ok=True)
    paths = {}
    for author, rows in sources.items():
        path = directory / (author.lower() + ".jsonl")
        path.write_bytes(pilot.jsonl_bytes(rows))
        paths[author] = path
    return paths


@pytest.fixture
def prepared(tmp_path, source_rows, public_partition):
    paths = write_sources(tmp_path / "inputs", source_rows)
    pins = pilot.current_pins(public_partition)
    artifacts = pilot.prepare_pilot(paths, pins, seed=713, partition=public_partition, public_fixtures=True)
    directory = tmp_path / "public-prepared"
    artifacts.write(directory)
    return directory, artifacts, paths, pins


def fixture_submissions(directory, source_rows, destination):
    manifest = pilot.decode((directory / "workflow.json").read_bytes())
    labels = {row["item_id"]: row["labels"] for rows in source_rows.values() for row in rows}
    destination.mkdir()
    paths = {}
    for channel, mapping in manifest["maps"].items():
        path = destination / (channel.replace("/", "-") + ".jsonl")
        path.write_bytes(pilot.jsonl_bytes([{"item_id": alias, "labels": deepcopy(labels[original])} for alias, original in mapping.items()]))
        paths[channel] = path
    return paths


def test_preparation_preserves_sources_and_strips_every_metadata_field(prepared, source_rows):
    directory, artifacts, paths, _ = prepared
    all_text = {r["text"] for rows in source_rows.values() for r in rows}
    manifest = pilot.decode(artifacts.files["workflow.json"])
    assert manifest["human_pilot_complete"] is False and manifest["public_synthetic_test_only"] is True
    aliases = set()
    for channel in manifest["maps"]:
        rows = pilot.read_jsonl(directory / (channel + ".jsonl"))
        assert all(set(r) == {"item_id", "text"} and r["text"] in all_text for r in rows)
        assert len(rows) == (10 if channel.startswith("blind/") else 4)
        assert not aliases & {r["item_id"] for r in rows}
        aliases.update(r["item_id"] for r in rows)
        payload = artifacts.files[channel + ".jsonl"]
        assert b'"labels"' not in payload and b"Filip" not in payload and b"Patrick" not in payload
    for author, path in paths.items():
        assert artifacts.files[f"sealed/{author.lower()}.jsonl"] == path.read_bytes()
    assert set(manifest["maps"]["joint/filip"].values()) == set(manifest["maps"]["joint/patrick"].values())
    assert len(manifest["pilot_text_sha256"]) == 20
    with pytest.raises(FileExistsError):
        artifacts.write(directory)


def test_seed_determinism_and_fresh_rounds(prepared, public_partition):
    _, artifacts, paths, pins = prepared
    assert pilot.prepare_pilot(paths, pins, seed=713, partition=public_partition, public_fixtures=True).files == artifacts.files
    different = pilot.prepare_pilot(paths, pins, seed=714, partition=public_partition, public_fixtures=True)
    assert different.files["blind/filip.jsonl"] != artifacts.files["blind/filip.jsonl"]


@pytest.mark.parametrize("seed,count", ((True, 4), (7, 3), (7, 21), (7, True)))
def test_joint_subset_and_seed_boundaries(prepared, public_partition, seed, count):
    _, _, paths, pins = prepared
    with pytest.raises(pilot.WorkflowError):
        pilot.prepare_pilot(paths, pins, seed=seed, joint_count=count, partition=public_partition, public_fixtures=True)


@pytest.mark.parametrize("problem", ("nine", "eleven", "duplicate-id", "duplicate-text", "final-id", "wrong-dataset",
                                   "wrong-pool", "wrong-stratum", "unknown-exercise", "missing-field", "extra-field", "bad-rpe", "bad-seal"))
def test_invalid_sources_do_not_create_output(tmp_path, source_rows, public_partition, problem):
    rows = source_rows["Filip"]
    if problem == "nine":
        rows.pop()
    elif problem == "eleven":
        rows.append(deepcopy(rows[-1]))
    elif problem in ("duplicate-id", "duplicate-text"):
        field = "item_id" if problem == "duplicate-id" else "text"
        rows[1][field] = rows[0][field]
    elif problem == "final-id":
        rows[0]["item_id"] = "gm-f-001"
    elif problem == "wrong-dataset":
        rows[0]["dataset"] = "final-golden-messages"
    elif problem == "wrong-pool":
        rows[0]["phrasing_family"] = "pf_dev_extractor"
    elif problem == "wrong-stratum":
        rows[0]["stratum"]["safety_class"] = "red"
    elif problem == "unknown-exercise":
        rows[0]["labels"]["exercise_id"] = "PUBLIC_INVENTED_NOT_D7"
    elif problem == "missing-field":
        del rows[0]["labels"]["rpe"]
    elif problem == "extra-field":
        rows[0]["labels"]["unapproved"] = True
    elif problem == "bad-rpe":
        rows[0]["labels"]["rpe"] = Decimal("10.0000000000000001")
    else:
        rows[0]["sealed_at"] = "not-an-ISO-date"
    paths = write_sources(tmp_path / "inputs", source_rows)
    with pytest.raises(ValueError):
        pilot.prepare_pilot(paths, pilot.current_pins(public_partition), seed=1, partition=public_partition, public_fixtures=True)
    assert not (tmp_path / "output").exists()


def test_pins_reject_stale_public_contract_before_reading_private_inputs(tmp_path, public_partition):
    pins = pilot.current_pins(public_partition)
    pins["files_sha256"]["data/golden/sampling_matrix.yaml"] = "0" * 64
    with pytest.raises(pilot.WorkflowError, match="pins changed"):
        pilot.prepare_pilot({"Filip": tmp_path / "missing-f", "Patrick": tmp_path / "missing-p"}, pins,
                            seed=1, partition=public_partition, public_fixtures=True)


def test_fixture_authorship_is_not_human_verification(prepared, public_partition, tmp_path, monkeypatch):
    _, artifacts, paths, pins = prepared
    with pytest.raises(pilot.WorkflowError, match="declaration"):
        pilot.prepare_pilot(paths, pins, seed=1, partition=public_partition)
    # Test the path guard against an isolated synthetic root; never probe the
    # actual restricted pilot directory, even for an expected rejection.
    with monkeypatch.context() as context:
        context.setattr(pilot, "ROOT", tmp_path / "PUBLIC-FIXTURE-ONLY-ROOT")
        with pytest.raises(pilot.WorkflowError, match="real golden"):
            artifacts.write(pilot.ROOT / "data/golden/pilot/DO-NOT-WRITE-PUBLIC-FIXTURES")


def test_cross_and_joint_same_id_projections_compatible_with_real_kappa(prepared, public_partition, source_rows, tmp_path):
    directory, _, _, _ = prepared
    paths = fixture_submissions(directory, source_rows, tmp_path / "fixture-submissions")
    artifacts = pilot.score_pilot(directory, paths, partition=public_partition, public_fixtures=True)
    out = tmp_path / "public-measurement"
    artifacts.write(out)
    assert pilot.decode(artifacts.files["measurement.json"])["human_pilot_complete"] is False
    for kind, size in (("cross", 20), ("joint", 4)):
        report = pilot.decode(artifacts.files[kind + "-kappa.json"])
        assert set(report["fields"]) == pilot.kappa.HEADLINE_FIELDS
        assert set(report["numeric_fields"]) == pilot.kappa.NUMERIC_FIELDS
        assert all(d["n_items"] == size for d in (*report["fields"].values(), *report["numeric_fields"].values()))
        command = [sys.executable, "-B", str(pilot.ROOT / "scripts/kappa.py"),
                   str(out / f"comparison/{kind}-filip.jsonl"), str(out / f"comparison/{kind}-patrick.jsonl"),
                   "--id-pointer", "/item_id", "--json"]
        for field in pilot.kappa.EXTRACTION_FIELDS:
            command.extend(("--field", f"{field}=/labels/{field}"))
        actual = subprocess.run(command, cwd=tmp_path, text=True, capture_output=True, check=False)
        assert actual.returncode == (1 if report["review_required"] else 0)
        assert pilot.decode(actual.stdout.encode("utf-8")) == report


@pytest.mark.parametrize("problem", ("missing", "duplicate", "unexpected", "partial", "extra-text"))
def test_invalid_blind_submissions_are_rejected(prepared, public_partition, source_rows, tmp_path, problem):
    directory = prepared[0]
    paths = fixture_submissions(directory, source_rows, tmp_path / "fixture-submissions")
    rows = pilot.read_jsonl(paths["blind/filip"])
    if problem == "missing":
        rows.pop()
    elif problem == "duplicate":
        rows[-1] = rows[0]
    elif problem == "unexpected":
        rows[0]["item_id"] = "unexpected"
    elif problem == "partial":
        del rows[0]["labels"]["outcome"]
    else:
        rows[0]["text"] = "__OPAQUE_TEST_TOKEN__"
    paths["blind/filip"].write_bytes(pilot.jsonl_bytes(rows))
    with pytest.raises(pilot.WorkflowError):
        pilot.score_pilot(directory, paths, partition=public_partition, public_fixtures=True)


def test_red_disagreements_are_listed_without_adjudicating(prepared, public_partition, source_rows, tmp_path):
    directory = prepared[0]
    paths = fixture_submissions(directory, source_rows, tmp_path / "fixture-submissions")
    rows = pilot.read_jsonl(paths["blind/filip"])
    chosen = next(row for row in rows if row["labels"]["triage_level"] != "red")
    chosen["labels"]["triage_level"] = "red"
    paths["blind/filip"].write_bytes(pilot.jsonl_bytes(rows))
    output = pilot.score_pilot(directory, paths, partition=public_partition, public_fixtures=True)
    measurement = pilot.decode(output.files["measurement.json"])
    assert measurement["review_required"] and len(measurement["red_vs_not_red_item_ids"]) == 1
    records = [pilot.decode(line) for line in output.files["disagreements.jsonl"].splitlines()]
    assert any(r["red_vs_not_red"] and r["adjudication_status"] == "pending" for r in records)


def test_decimal_precision_and_indicator_ineligible_rpe_are_preserved(prepared, public_partition, source_rows, tmp_path):
    directory = prepared[0]
    paths = fixture_submissions(directory, source_rows, tmp_path / "fixture-submissions")
    rows = pilot.read_jsonl(paths["blind/filip"])
    chosen = next(row for row in rows if row["labels"]["rpe"] == 8)
    chosen["labels"]["rpe"] = Decimal("8.0000000000000001")
    paths["blind/filip"].write_bytes(pilot.jsonl_bytes(rows))
    output = pilot.score_pilot(directory, paths, partition=public_partition, public_fixtures=True)
    assert b"8.0000000000000001" in output.files["comparison/cross-filip.jsonl"]
    assert b'"rpe":0' in output.files["comparison/cross-filip.jsonl"]
    report = pilot.decode(output.files["cross-kappa.json"])
    assert report["numeric_fields"]["rpe"]["agreements"] == 19
    assert report["numeric_fields"]["rpe"]["status"] == "reported_only"


def test_modified_seals_or_blind_package_fail_rebuild(prepared, public_partition, source_rows, tmp_path):
    directory = prepared[0]
    submissions = fixture_submissions(directory, source_rows, tmp_path / "fixture-submissions")
    path = directory / "blind/filip.jsonl"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(pilot.WorkflowError, match="changed after"):
        pilot.score_pilot(directory, submissions, partition=public_partition, public_fixtures=True)


@pytest.mark.parametrize("problem", ("missing-map", "missing-seed", "extra-field", "wrong-inventory-type"))
def test_corrupt_workflow_manifest_fails_closed(prepared, public_partition, source_rows, tmp_path, problem):
    directory = prepared[0]
    submissions = fixture_submissions(directory, source_rows, tmp_path / "fixture-submissions")
    path = directory / "workflow.json"
    manifest = pilot.decode(path.read_bytes())
    if problem == "missing-map":
        del manifest["maps"]
    elif problem == "missing-seed":
        del manifest["seed"]
    elif problem == "extra-field":
        manifest["extra"] = True
    else:
        manifest["artifact_sha256"] = []
    path.write_bytes(pilot.json_bytes(manifest))
    with pytest.raises(pilot.WorkflowError):
        pilot.score_pilot(directory, submissions, partition=public_partition, public_fixtures=True)


def test_cli_public_fixture_workflow_and_safe_errors(tmp_path, public_partition, source_rows, capsys):
    manifest = tmp_path / "PUBLIC-SYNTHETIC-PARTITION.yaml"
    manifest.write_text(yaml.safe_dump(public_partition.model_dump(mode="json")), encoding="utf-8")
    paths = write_sources(tmp_path / "inputs", source_rows)
    global_args = ["--partition", str(manifest), "--public-fixtures"]
    pins = tmp_path / "public-pins.json"
    assert pilot.main([*global_args, "pin", "--out", str(pins)]) == 0
    prepared_path = tmp_path / "prepared"
    arguments = [*global_args, "prepare", "--filip-sealed", str(paths["Filip"]), "--patrick-sealed", str(paths["Patrick"]),
                 "--pins", str(pins), "--seed", "713", "--out", str(prepared_path)]
    assert pilot.main(arguments) == 0
    assert pilot.main(arguments) == 2  # No overwrite.
    submissions = fixture_submissions(prepared_path, source_rows, tmp_path / "fixture-submissions")
    score = [*global_args, "score", "--workspace", str(prepared_path), "--out", str(tmp_path / "measurement")]
    for argument, channel in (("filip-blind", "blind/filip"), ("patrick-blind", "blind/patrick"),
                              ("filip-joint", "joint/filip"), ("patrick-joint", "joint/patrick")):
        score.extend(("--" + argument, str(submissions[channel])))
    assert pilot.main(score) in (0, 1)  # Undefined joint fields correctly demand review.
    captured = capsys.readouterr()
    assert "OPAQUE_PUBLIC_FIXTURE_TOKEN" not in captured.out + captured.err
    assert "Prepared public synthetic test artifacts only" in captured.out
