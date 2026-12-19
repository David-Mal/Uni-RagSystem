"""Provenance fields of the training manifests (issue F16). No ML imports."""

from __future__ import annotations

import hashlib
import inspect
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.training import provenance, train_classifier, train_qlora
from src.training.provenance import (
    REQUIRED_FIELDS,
    adapter_sha256,
    config_sha256,
    data_version,
    file_sha256,
    missing_fields,
    model_revision,
    run_provenance,
    text_sha256,
    write_manifest,
)


def test_required_fields_are_those_of_the_issue() -> None:
    # F16 item 3: commit, config hash, data file hash and data_version, base model id and revision, adapter SHA-256,
    # GPU name, wall time (plus git_dirty, which #129 added)
    assert set(REQUIRED_FIELDS) == {
        "git_commit", "git_dirty", "config_sha256", "train_file_sha256", "data_version",
        "base_model", "base_model_revision", "adapter_sha256", "gpu", "wall_seconds",
    }  # fmt: skip


def test_text_hash_is_the_same_with_crlf_and_lf(tmp_path: Path) -> None:
    lf, crlf = tmp_path / "lf.jsonl", tmp_path / "crlf.jsonl"
    lf.write_bytes(b'{"a": 1}\n{"b": 2}\n')
    crlf.write_bytes(b'{"a": 1}\r\n{"b": 2}\r\n')
    assert text_sha256(lf) == text_sha256(crlf) == hashlib.sha256(b'{"a": 1}\n{"b": 2}\n').hexdigest()


def test_binary_hash_keeps_the_raw_bytes(tmp_path: Path) -> None:
    blob = tmp_path / "w.bin"
    data = (bytes(range(256)) + b"\r\n") * 9000  # more than one 1 MiB chunk, with \r\n inside
    blob.write_bytes(data)
    assert file_sha256(blob) == hashlib.sha256(data).hexdigest() != text_sha256(blob)


def test_config_hash_ignores_key_order_but_not_values() -> None:
    a = {"seed": 13, "lora": {"r": 16, "alpha": 32}, "output_dir": "results/E3"}
    b = {"output_dir": "results/E3", "lora": {"alpha": 32, "r": 16}, "seed": 13}
    assert config_sha256(a) == config_sha256(b) != config_sha256({**a, "seed": 29})


def test_adapter_hash_is_the_hash_of_the_weights_file(tmp_path: Path) -> None:
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    assert adapter_sha256(adapter) is None  # a folder without weights: no adapter
    assert adapter_sha256(tmp_path / "missing") is None and adapter_sha256(None) is None
    (adapter / "adapter_model.safetensors").write_bytes(b"\x00weights\r\n")
    (adapter / "adapter_config.json").write_text("{}", encoding="utf-8")
    assert adapter_sha256(adapter) == hashlib.sha256(b"\x00weights\r\n").hexdigest()


@pytest.mark.parametrize(
    ("versions", "expected"),
    [
        (["train_v1", "train_v1"], "train_v1"),
        (["train_v1", "train_v1_unaudited"], "train_v1+train_v1_unaudited"),
        (["train_v1", None], "missing+train_v1"),
        ([None, None], None),
        ([], None),
    ],
)
def test_data_version(versions: list[str | None], expected: str | None) -> None:
    rows = [{"item_id": str(i)} | ({"data_version": v} if v else {}) for i, v in enumerate(versions)]
    assert data_version(rows) == expected


def test_model_revision_reads_the_loaded_commit() -> None:
    # transformers 4 recorded the commit on the config
    assert model_revision(SimpleNamespace(config=SimpleNamespace(_commit_hash="abc123"))) == "abc123"
    assert model_revision(SimpleNamespace(config=SimpleNamespace())) is None
    assert model_revision(object()) is None


def test_model_revision_falls_back_to_the_hub_cache_snapshot(tmp_path: Path) -> None:
    # transformers 5 does not: the commit is the snapshot folder of the cached config.json (no network needed)
    pytest.importorskip("huggingface_hub")
    commit = "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"
    repo = tmp_path / "models--Qwen--Qwen3-1.7B"
    (repo / "refs").mkdir(parents=True)
    (repo / "refs" / "main").write_text(commit, encoding="utf-8")
    (repo / "snapshots" / commit).mkdir(parents=True)
    (repo / "snapshots" / commit / "config.json").write_text("{}", encoding="utf-8")
    bare = SimpleNamespace(config=SimpleNamespace())
    assert model_revision(bare, "Qwen/Qwen3-1.7B", cache_dir=tmp_path) == commit
    assert model_revision(bare, "Qwen/Qwen3-1.7B", revision=commit, cache_dir=tmp_path) == commit
    assert model_revision(bare, "org/not-downloaded", cache_dir=tmp_path) is None


def _base_fields() -> dict:
    return {"base_model": "Qwen/Qwen3-1.7B", "train_file_sha256": "f" * 64}  # written by the scripts themselves


def test_a_manifest_with_the_provenance_has_every_required_field(tmp_path: Path) -> None:
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_model.safetensors").write_bytes(b"w")
    fields = run_provenance(
        cfg={"seed": 13},
        rows=[{"data_version": "train_v1"}],
        base_model_revision="rev1",
        adapter_dir=adapter,
        gpu="Tesla T4",
        wall_seconds=12.345,
        dirty=False,
    )
    manifest = {**_base_fields(), **fields}
    assert missing_fields(manifest) == []
    assert fields["data_version"] == "train_v1" and fields["base_model_revision"] == "rev1"
    assert fields["adapter_sha256"] == hashlib.sha256(b"w").hexdigest()
    assert fields["gpu"] == "Tesla T4" and fields["wall_seconds"] == 12.3 and fields["git_dirty"] is False
    assert fields["config_sha256"] == config_sha256({"seed": 13})
    write_manifest(tmp_path / "run_manifest.json", manifest)
    assert json.loads((tmp_path / "run_manifest.json").read_text(encoding="utf-8")) == manifest


def test_write_manifest_refuses_a_manifest_without_a_required_field(tmp_path: Path) -> None:
    manifest = {name: None for name in REQUIRED_FIELDS}
    del manifest["adapter_sha256"], manifest["wall_seconds"]
    with pytest.raises(ValueError, match="adapter_sha256, wall_seconds"):
        write_manifest(tmp_path / "run_manifest.json", manifest)
    assert not (tmp_path / "run_manifest.json").exists()


@pytest.mark.parametrize("module", [train_qlora, train_classifier], ids=["extractor", "classifier"])
def test_both_training_scripts_write_the_provenance(module: object) -> None:
    # main() needs a GPU, so check the wiring: the provenance is added and the manifest goes through write_manifest,
    # which refuses a manifest without every required field
    source = inspect.getsource(module.main)  # type: ignore[attr-defined]
    assert "run_provenance(" in source and "write_manifest(" in source and "run_manifest.json" in source
    assert module.write_manifest is provenance.write_manifest  # type: ignore[attr-defined]
    assert '"base_model": cfg["base_model"]' in source and '"train_file_sha256"' in source


def test_git_helpers_without_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_git(*args: object, **kwargs: object) -> None:
        raise OSError("git not found")

    monkeypatch.setattr(subprocess, "run", no_git)
    assert provenance.git_commit() is None and provenance.git_dirty() is None


def test_cli_prints_the_adapter_hash(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "adapter_model.safetensors").write_bytes(b"w")
    assert provenance.main([str(tmp_path)]) == 0
    assert capsys.readouterr().out.split()[0] == hashlib.sha256(b"w").hexdigest()
    assert provenance.main([str(tmp_path / "none")]) == 1
    assert provenance.main([]) == 2
