from pathlib import Path

import pytest

from scripts.tier1 import main
from src.tier1.common import decode, encode, write_new
from src.tier1.opengym import prepare, read_csv, source_index, validate_prepared
from src.tier1.schema import SourceDeclaration


@pytest.mark.parametrize("variant", (21, 26))
def test_structure_real_d5_and_exact_note_preservation(source_factory, recipe_factory, variant):
    source = source_factory(variant=variant)
    original = Path(source.path).read_bytes()
    files = prepare(source, recipe_factory(source), public_fixture=True, confirmed=False)
    _, rows = read_csv(files["scenario.csv"])
    _, original_rows = read_csv(original)
    assert rows == original_rows
    report = decode(files["preparation.json"])
    assert report["ingestion"]["status"] == "ok" and report["ingestion"]["reingestion_added"] == 0
    assert report["ingestion"]["canonical_sets"] == 6
    assert files["source.csv"] == original and Path(source.path).read_bytes() == original


def test_explicit_window_update_add_remove_and_replay_without_original(source_factory, recipe_factory, tmp_path):
    source = source_factory()
    idx = source_index(source, public_fixture=True, confirmed=False)
    columns, rows = read_csv(Path(source.path).read_bytes())
    note = '__SUPPLIED_OPAQUE_TOKEN__,"Y"\r\n__EXACT__'
    base = {"row_id": 6, "expected_row_sha256": idx["rows"][5]["row_sha256"], "changes": {"note": note},
            "added_row": None, "after_row_id": None, "reason": "PUBLIC EDIT FIXTURE", "author": "PUBLIC_FIXTURE_AUTHOR",
            "at": "2031-02-11", "notes_human_written": True}
    edits = [{"operation": "update", **base},
             {**base, "operation": "remove", "row_id": 5, "expected_row_sha256": idx["rows"][4]["row_sha256"], "changes": None},
             {**base, "operation": "add", "row_id": None, "expected_row_sha256": None, "changes": None,
              "added_row": rows[1], "after_row_id": 2}]
    recipe = recipe_factory(source, start_date=rows[1]["date"], end_date=rows[-1]["date"], edits=edits)
    files = prepare(source, recipe, public_fixture=True, confirmed=False)
    _, edited = read_csv(files["scenario.csv"])
    assert edited[-1]["note"] == note and edited[0] == edited[1]  # Intentional supplied duplicate.
    assert len(edited) == 5
    report = decode(files["preparation.json"])
    assert len(report["window_removed"]) == 1 and len(report["manual_edits"]) == 3
    output = tmp_path / "PUBLIC-PREPARED"
    write_new(output, files, public_fixture=True)
    Path(source.path).unlink()  # Our own public temporary source only; never a personal log.
    validate_prepared(output, public_fixture=True)


def test_invalid_edits_and_missing_human_note_declaration(source_factory, recipe_factory):
    source = source_factory()
    idx = source_index(source, public_fixture=True, confirmed=False)
    edit = {"operation": "update", "row_id": 1, "expected_row_sha256": idx["rows"][0]["row_sha256"],
            "changes": {"note": "__OPAQUE_PUBLIC_TOKEN__"}, "added_row": None, "after_row_id": None,
            "reason": "PUBLIC FIXTURE", "author": "PUBLIC_FIXTURE_AUTHOR", "at": "2031-02-11", "notes_human_written": False}
    with pytest.raises(ValueError):
        prepare(source, recipe_factory(source, edits=[edit]), public_fixture=True, confirmed=False)
    for changes in ({"expected_row_sha256": "0" * 64}, {"row_id": 99}, {"changes": {"made_up_column": "x"}}):
        with pytest.raises(ValueError):
            prepare(source, recipe_factory(source, edits=[{**edit, "notes_human_written": True, **changes}]), public_fixture=True, confirmed=False)


def test_unreadable_is_an_actual_d5_outcome_not_an_abstention(source_factory, recipe_factory):
    source = source_factory()
    idx = source_index(source, public_fixture=True, confirmed=False)
    edit = {"operation": "update", "row_id": 1, "expected_row_sha256": idx["rows"][0]["row_sha256"], "changes": {"weight": "-1"},
            "added_row": None, "after_row_id": None, "reason": "PUBLIC INVALID-INPUT FIXTURE", "author": "PUBLIC_FIXTURE_AUTHOR",
            "at": "2031-02-11", "notes_human_written": False}
    with pytest.raises(ValueError):
        prepare(source, recipe_factory(source, edits=[edit]), public_fixture=True, confirmed=False)
    files = prepare(source, recipe_factory(source, edits=[edit], validation_expectation="unreadable"), public_fixture=True, confirmed=False)
    assert decode(files["preparation.json"])["ingestion"]["status"] == "unreadable"


def test_permission_required_before_source_access(source_factory):
    source = source_factory()
    declared = SourceDeclaration.model_validate({**source.to_dict(), "path": "MISSING-PUBLIC-GUARD-FIXTURE.csv", "source_kind": "authorized-anonymized-log"})
    with pytest.raises(ValueError, match="operator must confirm"):
        source_index(declared, public_fixture=False, confirmed=False)


def test_tampering_and_no_overwrites(source_factory, recipe_factory, tmp_path):
    source = source_factory()
    files = prepare(source, recipe_factory(source), public_fixture=True, confirmed=False)
    target = tmp_path / "PUBLIC-PREPARED"
    write_new(target, files, public_fixture=True)
    with pytest.raises(FileExistsError):
        write_new(target, files, public_fixture=True)
    (target / "scenario.csv").write_bytes(files["scenario.csv"] + b"corrupt")
    with pytest.raises(ValueError, match="integrity"):
        validate_prepared(target, public_fixture=True)


def test_cli_source_index_and_prepare_do_not_echo_notes(source_factory, recipe_factory, tmp_path, capsys):
    source = source_factory()
    spec, recipe = tmp_path / "PUBLIC-SOURCE.json", tmp_path / "PUBLIC-RECIPE.json"
    spec.write_bytes(encode(source.to_dict()))
    recipe.write_bytes(encode(recipe_factory(source).to_dict()))
    assert main(["--public-fixtures", "source-index", "--source-spec", str(spec), "--out", str(tmp_path / "index")]) == 0
    assert main(["--public-fixtures", "prepare", "--source-spec", str(spec), "--recipe", str(recipe), "--out", str(tmp_path / "case")]) == 0
    assert "OPAQUE_PUBLIC_TOKEN" not in capsys.readouterr().out
