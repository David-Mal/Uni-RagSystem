"""Provenance of a training run: the fields every ``run_manifest.json`` must carry (issue F16, plan §8.1).

A run can be reproduced from the commit history only if its manifest says which code, config, data and base model it
used, which adapter it produced, on which GPU and how long it took. Adapters are never committed (``.gitignore``):
they go to the team's adapter repo (``docs/training-runbook.md``) and the manifest refers to them by SHA-256.

    python -m src.training.provenance results/E3/<experiment>/<run_id>/adapter   # SHA-256 to compare with a manifest

No ML imports: the training scripts pass in what they read from torch and transformers.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = (
    "git_commit",
    "git_dirty",
    "config_sha256",
    "train_file_sha256",
    "data_version",
    "base_model",
    "base_model_revision",
    "adapter_sha256",
    "gpu",
    "wall_seconds",
)
"""Every training manifest has these keys. A value may be ``None`` when it does not apply, for example
``adapter_sha256`` of a smoke run that saves no adapter, or ``gpu`` on a CPU."""

ADAPTER_WEIGHTS = "adapter_model.safetensors"


def text_sha256(path: Path) -> str:
    """SHA-256 of a text file with CRLF read as LF, so that a checkout gives the same hash on every OS."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def file_sha256(path: Path) -> str:
    """SHA-256 of the raw bytes, for binary files such as adapter weights."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def config_sha256(cfg: Mapping[str, Any]) -> str:
    """SHA-256 of the config the run used (after command-line overrides); the key order does not matter."""
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def adapter_sha256(adapter_dir: Path | None) -> str | None:
    """SHA-256 of ``adapter_model.safetensors`` in ``adapter_dir``, or ``None`` when the run saved no adapter."""
    if adapter_dir is None:
        return None
    weights = Path(adapter_dir) / ADAPTER_WEIGHTS
    return file_sha256(weights) if weights.is_file() else None


def data_version(rows: Iterable[Mapping[str, Any]]) -> str | None:
    """The ``data_version`` of the training items.

    One version gives that version. Several give them sorted and joined with ``+``; items without a version count as
    ``missing``. ``None`` when no item has a version (the triage items before ``train_v1``).
    """
    versions = {row.get("data_version") or "missing" for row in rows}
    if versions <= {"missing"}:
        return None
    return "+".join(sorted(versions))


def git_commit() -> str | None:
    """The ``HEAD`` commit, or ``None`` outside a git checkout."""
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def git_dirty() -> bool | None:
    """True if tracked files differ from ``HEAD`` (the run used uncommitted code), ``None`` without git."""
    try:
        cmd = ["git", "status", "--porcelain", "--untracked-files=no"]
        return bool(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return None


def model_revision(
    model: Any, name: str | None = None, revision: str | None = None, cache_dir: str | Path | None = None
) -> str | None:
    """The Hugging Face commit of the base model weights that ``from_pretrained`` loaded.

    transformers 4 records it as ``model.config._commit_hash``; transformers 5 does not, so the commit is read from the
    snapshot folder of ``name`` in the local Hub cache, where ``from_pretrained`` has just put the files (works
    offline). ``None`` for a local model folder or without ``huggingface_hub``.
    """
    commit = getattr(getattr(model, "config", None), "_commit_hash", None)
    if commit or name is None:
        return commit
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:  # pragma: no cover - huggingface_hub comes with transformers
        return None
    path = try_to_load_from_cache(name, "config.json", cache_dir=cache_dir, revision=revision)
    parts = Path(path).parts if isinstance(path, str) else ()
    return parts[parts.index("snapshots") + 1] if "snapshots" in parts[:-1] else None


def run_provenance(
    *,
    cfg: Mapping[str, Any],
    rows: Iterable[Mapping[str, Any]],
    base_model_revision: str | None,
    adapter_dir: Path | None,
    gpu: str | None,
    wall_seconds: float,
    dirty: bool | None,
) -> dict[str, Any]:
    """The provenance fields a training script adds to its manifest.

    The script itself writes ``base_model`` and ``train_file_sha256``. Pass ``dirty`` as checked when the run started:
    the code that trained is the code at that moment.
    """
    return {
        "git_commit": git_commit(),
        "git_dirty": dirty,
        "config_sha256": config_sha256(cfg),
        "data_version": data_version(rows),
        "base_model_revision": base_model_revision,
        "adapter_sha256": adapter_sha256(adapter_dir),
        "gpu": gpu,
        "wall_seconds": round(wall_seconds, 1),
    }


def missing_fields(manifest: Mapping[str, Any]) -> list[str]:
    """The required fields that ``manifest`` lacks."""
    return [name for name in REQUIRED_FIELDS if name not in manifest]


def write_manifest(path: Path, manifest: Mapping[str, Any]) -> None:
    """Write ``run_manifest.json``; refuses a manifest without every field of ``REQUIRED_FIELDS``."""
    missing = missing_fields(manifest)
    if missing:
        raise ValueError(f"run manifest lacks {', '.join(missing)}")
    Path(path).write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """Print the adapter SHA-256 of each directory given."""
    dirs = sys.argv[1:] if argv is None else argv
    if not dirs:
        print("usage: python -m src.training.provenance ADAPTER_DIR [ADAPTER_DIR ...]", file=sys.stderr)
        return 2
    status = 0
    for d in dirs:
        sha = adapter_sha256(Path(d))
        if sha is None:
            print(f"no {ADAPTER_WEIGHTS} in {d}", file=sys.stderr)
            status = 1
        else:
            print(f"{sha}  {Path(d).as_posix()}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
