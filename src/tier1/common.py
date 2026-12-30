"""Small deterministic private-artifact helpers; no dataset defaults or discovery."""

from collections.abc import Mapping, Sequence
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import subprocess


class WorkflowError(ValueError):
    """Static diagnostics must not echo private log text, notes or labels."""


def checkout_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--verify", "HEAD"], cwd=Path(__file__).resolve().parents[2],
            stderr=subprocess.DEVNULL, text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise WorkflowError("Tier 1 preparation requires a Git checkout with a known commit") from exc


def require_separate_paths(shared: Path, *private: Path) -> None:
    shared = shared.resolve()
    for path in private:
        resolved = path.resolve()
        if shared.is_relative_to(resolved) or resolved.is_relative_to(shared):
            raise WorkflowError("Shared review and private paths must not overlap")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise WorkflowError("Duplicate JSON key")
        result[key] = value
    return result


def _number(value):
    result = float(value)
    if not math.isfinite(result):
        raise WorkflowError("Non-finite JSON number")
    return result


def _constant(value):
    raise WorkflowError("Non-finite JSON constant")


def decode(data: bytes):
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique, parse_float=_number, parse_constant=_constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise WorkflowError("Invalid JSON artifact") from exc


def jsonl(data: bytes) -> list[dict]:
    rows = [decode(line) for line in data.splitlines()]
    if not rows or any(not isinstance(row, dict) for row in rows):
        raise WorkflowError("Nonempty JSONL object inventory required")
    return rows


def jsonl_bytes(rows: Sequence[Mapping]) -> bytes:
    return b"".join(encode(row) for row in rows)


def write_new(directory: Path, files: Mapping[str, bytes], *, public_fixture: bool) -> None:
    root = Path(__file__).resolve().parents[2]
    target = directory.resolve()
    if public_fixture and target.is_relative_to(root / "data/golden"):
        raise WorkflowError("Public fixtures cannot enter the actual golden directory")
    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or any(char in name for char in ("\\", ":")):
            raise WorkflowError("Unsafe artifact path")
    target.mkdir(parents=True, exist_ok=False)
    for name, content in sorted(files.items(), key=lambda item: (item[0].endswith("manifest.json"), item[0])):
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)


def inventory(files: Mapping[str, bytes]) -> dict[str, str]:
    return {name: digest(content) for name, content in sorted(files.items())}


def check_files(directory: Path, hashes: Mapping[str, str], expected: set[str]) -> dict[str, bytes]:
    if set(hashes) != expected:
        raise WorkflowError("Incomplete or unexpected artifact inventory")
    result = {}
    for name in sorted(expected):
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise WorkflowError("Artifact is missing or is not a regular file")
        result[name] = path.read_bytes()
        if digest(result[name]) != hashes[name]:
            raise WorkflowError("Artifact integrity mismatch")
    return result
