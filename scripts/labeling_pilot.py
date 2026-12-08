"""Local human-operated Fi1 pilot preparation, blinding and agreement workflow.

This program never authors text, assigns labels or adjudicates. Its only text
operation is copying exact supplied strings. It is NOT the official Fi4 golden
validator. AI validation uses opaque public fixture sentinels in temporary files.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path, PurePosixPath
import random
import sys
from types import MappingProxyType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import kappa  # noqa: E402
from src.datagen.partition import Partition, load_partition  # noqa: E402
from src.exercises.loader import exercise_ids  # noqa: E402
from src.schemas import SCHEMA_VERSION, ExtractionResult  # noqa: E402

AUTHORS = ("Filip", "Patrick")
DATASET = "fi1-pilot"
PILOT_ITEMS = 20  # Issue #7: ten per author; this is not the final 250-item set.
JOINT_MINIMUM = 4  # Plan 3.2: at least 20% of this 20-item pilot, separately blind.
PUBLIC_COMPONENTS = (
    "docs/labeling-guideline.md", "docs/indicator-spec.md", "configs/indicators.yaml", "configs/gate_rules.yaml",
    "src/schemas/enums.py", "src/schemas/models.py", "src/schemas/json_schema.py", "src/schemas/version.py",
    "schemas/extraction_result.json", "schemas/load.json", "src/exercises/loader.py", "data/exercises/SOURCE.md",
    "data/exercises/free-exercise-db.json", "data/golden/sampling_matrix.yaml", "src/datagen/partition.py",
    "scripts/kappa.py", "scripts/labeling_pilot.py",
)
PACKAGE_NAMES = (
    "sealed/filip.jsonl", "sealed/patrick.jsonl", "blind/filip.jsonl", "blind/patrick.jsonl",
    "joint/filip.jsonl", "joint/patrick.jsonl", "pins.json",
)


class WorkflowError(ValueError):
    """Invalid workflow input; errors must not echo private text or labels."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value: object) -> str:
    """Deterministic JSON without rounding exact decimal agreement categories."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise WorkflowError("Non-finite JSON number.")
        return str(value)
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise WorkflowError("JSON object keys must be strings.")
        return "{" + ",".join(json.dumps(key) + ":" + encode(value[key]) for key in sorted(value)) + "}"
    if isinstance(value, (tuple, list)):
        return "[" + ",".join(encode(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def json_bytes(value: object) -> bytes:
    return (encode(value) + "\n").encode("utf-8")


def jsonl_bytes(records: Sequence[dict]) -> bytes:
    return b"".join(json_bytes(record) for record in records)


def decode(data: bytes) -> object:
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=kappa._unique_object,
                          parse_constant=kappa._reject_constant, parse_float=kappa._finite_float)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise WorkflowError("Invalid JSON; duplicate keys and non-finite numbers are rejected.") from exc


def read_jsonl(path: Path) -> list[dict]:
    return _jsonl_snapshot(path.read_bytes())


def _jsonl_snapshot(data: bytes) -> list[dict]:
    rows = []
    for line in data.decode("utf-8-sig").splitlines():
        row = decode(line.encode("utf-8"))
        if not isinstance(row, dict):
            raise WorkflowError("Every JSONL line must be an object.")
        rows.append(row)
    if not rows:
        raise WorkflowError("Empty JSONL input.")
    return rows


def _object(value: object, required: set[str], optional=frozenset()) -> dict:
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - optional:
        raise WorkflowError("Missing or unknown workflow fields.")
    return value


def _nonempty(value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise WorkflowError("Required text/identifier metadata is empty or invalid.")


def _f2_numbers(value: object) -> object:
    if isinstance(value, Decimal):
        return float(value)  # Validation only; serialization/comparison retains the original Decimal.
    if isinstance(value, dict):
        return {key: _f2_numbers(item) for key, item in value.items()}
    return value


def validate_labels(labels: object, known_ids: frozenset[str]) -> dict:
    if not isinstance(labels, dict) or set(labels) != set(kappa.EXTRACTION_FIELDS):
        raise WorkflowError("Labels require exactly the seven F2 extraction fields.")
    try:
        for field in kappa.EXTRACTION_FIELDS:
            kappa._label_category(field, labels[field])
        ExtractionResult.model_validate(_f2_numbers(labels), context={"exercise_ids": known_ids})
    except (ValueError, TypeError, OverflowError) as exc:
        raise WorkflowError("Labels fail the current full F2/D7 contract.") from exc
    return labels


def current_pins(partition: Partition | None = None) -> dict:
    """Public contracts only; never reads golden messages or family descriptions."""
    partition = load_partition() if partition is None else partition
    membership = {
        "manifest_version": partition.manifest_version,
        "seeds": {pool: partition.seed_range(pool) for pool in ("train", "dev", "golden")},
        "golden_ids": {section: partition.members(section, "golden") for section in
                       ("personas", "scenario_templates", "phrasing_families")},
        "consumers": {f.id: f.consumer for f in partition.phrasing_families["golden"]},
    }
    official = ROOT / "scripts/validate_golden.py"
    return {
        "format": "fi1-contract-pins-v1", "schema_version": SCHEMA_VERSION,
        "files_sha256": {name: sha256((ROOT / name).read_bytes()) for name in PUBLIC_COMPONENTS},
        "d7_exercise_count": len(exercise_ids()), "partition_membership_sha256": sha256(json_bytes(membership)),
        "manifest_version": partition.manifest_version,
        "official_golden_validator": {"present": official.is_file(), "sha256": sha256(official.read_bytes()) if official.is_file() else None},
        "human_approvals": "not verified; hashes are version pins, not approvals",
    }


def check_pins(pins: object, partition: Partition) -> dict:
    if pins != current_pins(partition):
        raise WorkflowError("Public schema/matrix/guideline/partition pins changed; retain the old round and pin a reviewed new round.")
    return pins


def _read_sources(
    paths: Mapping[str, Path], partition: Partition, *, public_fixtures: bool,
) -> tuple[dict[str, list[dict]], dict[str, bytes]]:
    if set(paths) != set(AUTHORS) or paths["Filip"].resolve() == paths["Patrick"].resolve():
        raise WorkflowError("Two distinct author source files are required.")
    matrix = decode((ROOT / "data/golden/sampling_matrix.yaml").read_bytes())
    cells = {(c["safety_class"], c["exercise_family"], c["trap_type"]): c for c in matrix["cells"]}
    consumers = {f.id: f.consumer for f in partition.phrasing_families["golden"]}
    known_ids = frozenset(exercise_ids())
    sources, snapshots, identifiers, texts = {}, {}, set(), set()
    required = {"dataset", "source_kind", "item_id", "text", "labels", "author", "sealed_at", "stratum", "phrasing_family", "persona_id"}
    for author in AUTHORS:
        snapshots[author] = paths[author].read_bytes()
        rows = _jsonl_snapshot(snapshots[author])
        if len(rows) != PILOT_ITEMS // 2:
            raise WorkflowError("The pilot requires exactly ten human-authored inputs per author.")
        for row in rows:
            _object(row, required)
            if row["dataset"] != DATASET or row["author"] != author:
                raise WorkflowError("Wrong dataset/author; final golden messages are not pilot inputs.")
            expected_kind = "public-synthetic-test-fixture" if public_fixtures else "human/no-LLM"
            if row["source_kind"] != expected_kind:
                raise WorkflowError("Source declaration does not match the human/explicit public-fixture mode.")
            for name in ("item_id", "text", "sealed_at", "phrasing_family", "persona_id"):
                _nonempty(row[name])
            if row["item_id"].startswith(("gm-f-", "gm-p-")):
                raise WorkflowError("Final-message identifiers must not be used for the separate pilot.")
            try:
                if "T" in row["sealed_at"]:
                    datetime.fromisoformat(row["sealed_at"])
                else:
                    date.fromisoformat(row["sealed_at"])
            except ValueError as exc:
                raise WorkflowError("sealed_at must be a human-supplied ISO date/time.") from exc
            validate_labels(row["labels"], known_ids)
            if row["item_id"] in identifiers or sha256(row["text"].encode("utf-8")) in texts:
                raise WorkflowError("Duplicate pilot identifier or exact text.")
            identifiers.add(row["item_id"])
            texts.add(sha256(row["text"].encode("utf-8")))
            stratum = _object(row["stratum"], {"safety_class", "exercise_family", "trap_type"})
            for value in stratum.values():
                _nonempty(value)
            key = tuple(stratum[name] for name in ("safety_class", "exercise_family", "trap_type"))
            if key not in cells or row["labels"]["triage_level"] != stratum["safety_class"]:
                raise WorkflowError("Author-sealed class/stratum does not match an authorized matrix cell.")
            if row["phrasing_family"] not in matrix["phrasing_families"] or not any(
                part["phrasing_family"] == row["phrasing_family"] and part["by_author"][author] > 0
                for part in cells[key]["allocations"]
            ):
                raise WorkflowError("Phrasing family is not allocated to this author in this matrix cell.")
            partition.assert_in_pool("golden", personas=row["persona_id"], phrasing_families=row["phrasing_family"])
            if consumers.get(row["phrasing_family"]) != "messages":
                raise WorkflowError("Pilot phrasing must use the golden messages consumer.")
        sources[author] = sorted(rows, key=lambda row: row["item_id"])
    return sources, snapshots


@dataclass(frozen=True)
class Artifacts:
    files: Mapping[str, bytes]
    public_fixtures: bool

    def __post_init__(self) -> None:
        for name, value in self.files.items():
            path = PurePosixPath(name)
            if path.is_absolute() or any(p in (".", "..") for p in path.parts) or any(c in name for c in ("\\", ":")) or not isinstance(value, bytes):
                raise WorkflowError("Invalid artifact path/content.")
        object.__setattr__(self, "files", MappingProxyType(dict(self.files)))

    def write(self, directory: Path) -> None:
        target = directory.resolve()
        if self.public_fixtures and target.is_relative_to(ROOT / "data/golden"):
            raise WorkflowError("Public fixtures cannot be written into the real golden directory.")
        if not self.public_fixtures and "pilot" not in {p.lower() for p in target.parts}:
            raise WorkflowError("Human pilot output must remain in a separate pilot directory.")
        target.mkdir(parents=True, exist_ok=False)
        # A partial OS write is not complete. Inventory/manifest validation on
        # later reads rejects incomplete packages. Existing files are never replaced.
        for name, data in sorted(self.files.items(), key=lambda item: (item[0] == "workflow.json", item[0])):
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)


def prepare_pilot(
    paths: Mapping[str, Path], pins: dict, *, seed: int, joint_count: int = JOINT_MINIMUM,
    partition: Partition | None = None, public_fixtures: bool = False,
) -> Artifacts:
    if type(seed) is not int or type(joint_count) is not int or not JOINT_MINIMUM <= joint_count <= PILOT_ITEMS:
        raise WorkflowError("Strict integer seed and joint subset size 4-20 are required.")
    partition = load_partition() if partition is None else partition
    check_pins(pins, partition)
    sources, source_snapshots = _read_sources(paths, partition, public_fixtures=public_fixtures)
    all_rows = sorted((row for rows in sources.values() for row in rows), key=lambda row: row["item_id"])
    chosen = random.Random(f"{seed}:joint-selection").sample(all_rows, joint_count)
    files, maps = {}, {}

    def package(channel, rows):
        shuffled = list(rows)
        random.Random(f"{seed}:{channel}").shuffle(shuffled)
        mapping, review = {}, []
        for row in shuffled:
            alias = "b-" + sha256(f"{seed}\0{channel}\0{row['item_id']}".encode("utf-8"))[:24]
            if alias in mapping:
                raise WorkflowError("Blind alias collision.")
            mapping[alias] = row["item_id"]
            review.append({"item_id": alias, "text": row["text"]})  # Whitelist only; never copy metadata or labels.
        maps[channel] = mapping
        files[channel + ".jsonl"] = jsonl_bytes(review)

    for index, author in enumerate(AUTHORS):
        name = author.lower()
        files[f"sealed/{name}.jsonl"] = source_snapshots[author]
        package(f"blind/{name}", sources[AUTHORS[1 - index]])
        package(f"joint/{name}", chosen)
    files["pins.json"] = json_bytes(pins)
    manifest = {
        "format": "fi1-pilot-workflow-v1", "dataset": DATASET, "seed": seed,
        "joint_count": joint_count, "public_synthetic_test_only": public_fixtures,
        "maps": maps, "artifact_sha256": {name: sha256(files[name]) for name in PACKAGE_NAMES},
        "pilot_text_sha256": sorted(sha256(row["text"].encode("utf-8")) for row in all_rows),
        "human_role_and_independence_verification": "not performed by software",
        "policy_approval_verification": "not performed by software",
        "human_pilot_complete": False,
    }
    files["workflow.json"] = json_bytes(manifest)
    return Artifacts(files, public_fixtures)


def _load_package(directory: Path, partition: Partition, public_fixtures: bool):
    manifest = decode((directory / "workflow.json").read_bytes())
    _object(manifest, {
        "format", "dataset", "seed", "joint_count", "public_synthetic_test_only", "maps", "artifact_sha256",
        "pilot_text_sha256", "human_role_and_independence_verification", "policy_approval_verification", "human_pilot_complete",
    })
    if not isinstance(manifest, dict) or manifest.get("format") != "fi1-pilot-workflow-v1" or manifest.get("dataset") != DATASET or manifest.get("public_synthetic_test_only") is not public_fixtures:
        raise WorkflowError("Wrong pilot package or public-fixture mode.")
    if not isinstance(manifest["artifact_sha256"], dict) or set(manifest["artifact_sha256"]) != set(PACKAGE_NAMES):
        raise WorkflowError("Incomplete pilot inventory.")
    for name in PACKAGE_NAMES:
        if sha256((directory / name).read_bytes()) != manifest["artifact_sha256"][name]:
            raise WorkflowError("Pilot package changed after preparation.")
    pins = decode((directory / "pins.json").read_bytes())
    sources = {author: directory / f"sealed/{author.lower()}.jsonl" for author in AUTHORS}
    rebuilt = prepare_pilot(sources, pins, seed=manifest["seed"], joint_count=manifest["joint_count"],
                            partition=partition, public_fixtures=public_fixtures)
    # Rebuild checks mapping, hashes, exact blind payloads, pool membership and
    # fresh joint aliases rather than trusting caller-edited private metadata.
    if any((directory / name).read_bytes() != content for name, content in rebuilt.files.items()):
        raise WorkflowError("Pilot package differs from its deterministic sealed-source rebuild.")
    rows, _ = _read_sources(sources, partition, public_fixtures=public_fixtures)
    return manifest, rows


def _submissions(snapshot: bytes, mapping: Mapping) -> dict[str, dict]:
    rows = _jsonl_snapshot(snapshot)
    known = frozenset(exercise_ids())
    received = {}
    for row in rows:
        _object(row, {"item_id", "labels"})
        _nonempty(row["item_id"])
        if row["item_id"] not in mapping or row["item_id"] in received:
            raise WorkflowError("Missing, duplicate, or unexpected blind submission identifier.")
        received[row["item_id"]] = validate_labels(row["labels"], known)
    if set(received) != set(mapping):
        raise WorkflowError("Blind submission must label every assigned item exactly once.")
    return {mapping[alias]: labels for alias, labels in received.items()}


def _compare(left: Mapping, right: Mapping):
    fields = [kappa.FieldSpec(name, f"/labels/{name}") for name in kappa.EXTRACTION_FIELDS]

    def categories(records):
        return {("string", identifier): {name: kappa._label_category(name, labels[name]) for name in kappa.EXTRACTION_FIELDS}
                for identifier, labels in records.items()}
    report = kappa.compare_annotations(categories(left), categories(right), fields)
    disagreements = []
    for identifier in sorted(left):
        changed = [name for name in kappa.EXTRACTION_FIELDS if kappa._label_category(name, left[identifier][name]) !=
                   kappa._label_category(name, right[identifier][name])]
        if changed:
            disagreements.append({
                "item_id": identifier, "fields": changed,
                "red_vs_not_red": (left[identifier]["triage_level"] == "red") != (right[identifier]["triage_level"] == "red"),
                "filip_labels": left[identifier], "patrick_labels": right[identifier], "adjudication_status": "pending",
            })
    return report, disagreements


def score_pilot(
    directory: Path, submissions: Mapping[str, Path], *, partition: Partition | None = None,
    public_fixtures: bool = False,
) -> Artifacts:
    partition = load_partition() if partition is None else partition
    manifest, sources = _load_package(directory, partition, public_fixtures)
    channels = {f"{kind}/{author.lower()}" for kind in ("blind", "joint") for author in AUTHORS}
    if set(submissions) != channels or len({p.resolve() for p in submissions.values()}) != len(channels):
        raise WorkflowError("All four independent blind/joint submission files must be present before comparison.")
    snapshots = {channel: submissions[channel].read_bytes() for channel in sorted(channels)}
    submitted = {channel: _submissions(snapshots[channel], manifest["maps"][channel]) for channel in sorted(channels)}
    cross = {author: {row["item_id"]: row["labels"] for row in sources[author]} for author in AUTHORS}
    for author in AUTHORS:
        cross[author].update(submitted[f"blind/{author.lower()}"])
        if len(cross[author]) != PILOT_ITEMS:
            raise WorkflowError("Each cross comparison must contain the same 20 pilot identifiers.")
    files = {f"submissions/{channel.replace('/', '-')}.jsonl": snapshot for channel, snapshot in snapshots.items()}
    results = {}
    disagreements = []
    for kind in ("cross", "joint"):
        left, right = (cross["Filip"], cross["Patrick"]) if kind == "cross" else (submitted["joint/filip"], submitted["joint/patrick"])
        report, changes = _compare(left, right)
        results[kind] = report
        for author, labels in (("filip", left), ("patrick", right)):
            files[f"comparison/{kind}-{author}.jsonl"] = jsonl_bytes([
                {"item_id": identifier, "labels": labels[identifier]} for identifier in sorted(labels)
            ])
        files[f"{kind}-kappa.json"] = json_bytes(report)
        disagreements.extend({"study": kind, **item} for item in changes)
    files["disagreements.jsonl"] = jsonl_bytes(disagreements)
    files["measurement.json"] = json_bytes({
        "dataset": DATASET, "public_synthetic_test_only": public_fixtures, "pilot_items": PILOT_ITEMS,
        "joint_items": manifest["joint_count"], "threshold": kappa.AGREEMENT_THRESHOLD,
        "review_required": any(report["review_required"] for report in results.values()),
        "all_disagreements_require_human_review": bool(disagreements),
        "red_vs_not_red_item_ids": sorted({d["item_id"] for d in disagreements if d["red_vs_not_red"]}),
        "human_pilot_complete": False, "adjudication": "pending; no labels chosen by this program",
        "workflow_sha256": sha256((directory / "workflow.json").read_bytes()),
        "submission_sha256": {channel: sha256(snapshot) for channel, snapshot in snapshots.items()},
        "artifact_sha256": {name: sha256(content) for name, content in sorted(files.items())},
    })
    return Artifacts(files, public_fixtures)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partition", type=Path, help="P1 public manifest; no restricted family descriptions")
    parser.add_argument("--public-fixtures", action="store_true", help="explicit synthetic-test mode; never human pilot evidence")
    commands = parser.add_subparsers(dest="command", required=True)
    pin = commands.add_parser("pin", help="snapshot current public contract hashes; no pilot inputs")
    pin.add_argument("--out", type=Path, required=True)
    prepare = commands.add_parser("prepare", help="private coordinator strips metadata and rerandomizes existing human items")
    prepare.add_argument("--filip-sealed", type=Path, required=True)
    prepare.add_argument("--patrick-sealed", type=Path, required=True)
    prepare.add_argument("--pins", type=Path, required=True)
    prepare.add_argument("--seed", type=int, required=True, help="private coordinator seed; do not share with annotators")
    prepare.add_argument("--joint-count", type=int, default=JOINT_MINIMUM)
    prepare.add_argument("--out", type=Path, required=True)
    score = commands.add_parser("score", help="assemble same-ID projections and call the existing seven-field kappa implementation")
    score.add_argument("--workspace", type=Path, required=True)
    for option in ("filip-blind", "patrick-blind", "filip-joint", "patrick-joint"):
        score.add_argument("--" + option, type=Path, required=True)
    score.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.out.exists():
            raise WorkflowError("Output already exists; preserve the earlier round and use a new path.")
        partition = load_partition(args.partition) if args.partition else load_partition()
        if args.command == "pin":
            data = json_bytes(current_pins(partition))
            with args.out.open("xb") as stream:
                stream.write(data)
            print("Pinned public schema, guideline, vocabulary, matrix and partition contracts; no human approval implied.")
            return 0
        if args.command == "prepare":
            artifacts = prepare_pilot({"Filip": args.filip_sealed, "Patrick": args.patrick_sealed}, decode(args.pins.read_bytes()),
                                      seed=args.seed, joint_count=args.joint_count, partition=partition, public_fixtures=args.public_fixtures)
        else:
            artifacts = score_pilot(args.workspace, {
                "blind/filip": args.filip_blind, "blind/patrick": args.patrick_blind,
                "joint/filip": args.filip_joint, "joint/patrick": args.patrick_joint,
            }, partition=partition, public_fixtures=args.public_fixtures)
        artifacts.write(args.out)
        print("Prepared public synthetic test artifacts only." if args.public_fixtures else
              "Prepared private pilot artifacts. Human authorship, independence, policy approval and closure remain human checks.")
        if args.command == "score" and decode(artifacts.files["measurement.json"])["review_required"]:
            print("Headline agreement or red/non-red adjudication requires review. See the private reports.")
            return 1
        return 0
    except (ValueError, TypeError, OSError, UnicodeError, RecursionError) as exc:
        # Domain validators never include source text/labels. Do not print a
        # Pydantic error, a rejected row, or an exception traceback here.
        if not isinstance(exc, WorkflowError):
            print("Pilot workflow failed: invalid inputs or inaccessible paths. No approval or measurement claimed.", file=sys.stderr)
        else:
            print(f"Pilot workflow failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
