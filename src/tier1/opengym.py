"""Explicit private source/edit preparation; no invented rows, notes or scenarios."""

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
from pathlib import Path
import re
from tempfile import TemporaryDirectory

# Reuse the merged public D2 layouts, not the simulator's annotation/generation.
from src.sim.opengym import COLUMNS_21, COLUMNS_26, TIMESTAMP_FORMAT

from .common import WorkflowError, check_files, checkout_commit, decode, digest, encode, inventory
from .schema import EditRecipe, SourceDeclaration

CASE_FILES = {"source.csv", "source-declaration.json", "recipe.json", "scenario.csv", "input.json", "preparation.json"}
NOTE_COLUMNS = {"workout_note", "note", "set_note"}


def read_csv(data: bytes):
    try:
        text = data.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        columns = tuple(next(reader))
        if columns not in (COLUMNS_21, COLUMNS_26):
            raise WorkflowError("Source requires one documented OpenGym header layout")
        rows = []
        for line in reader:
            if len(line) != len(columns):
                raise WorkflowError("CSV row/header width mismatch")
            rows.append(dict(zip(columns, line, strict=True)))
        if not rows:
            raise WorkflowError("Source has no set rows")
        return columns, rows
    except (UnicodeError, csv.Error, StopIteration) as exc:
        raise WorkflowError("Cannot decode the supplied OpenGym source structure") from exc


def serialize(columns, rows) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def structure_issues(columns, rows) -> list[str]:
    """D2 source checks only; D5 performs the actual canonical validation next."""
    issues, starts, indices = set(), [], {}
    if not rows:
        return ["no_set_rows"]
    for row in rows:
        if set(row) != set(columns) or any(not isinstance(value, str) for value in row.values()):
            issues.add("row_fields")
            continue
        try:
            start = datetime.strptime(row["start_time"], TIMESTAMP_FORMAT)
            end = datetime.strptime(row["end_time"], TIMESTAMP_FORMAT)
            if start.strftime(TIMESTAMP_FORMAT) != row["start_time"] or end.strftime(TIMESTAMP_FORMAT) != row["end_time"] or end < start or row["date"] != start.strftime("%Y-%m-%d"):
                issues.add("timestamps")
            starts.append(start)
        except ValueError:
            issues.add("timestamps")
        if not re.fullmatch(r"[0-9]{4}", row["exercise_id"]) or not row["exercise"] or not row["workout"]:
            issues.add("source_identity")
        if row["set_type"] not in ("normal", "warmup", "failure"):
            issues.add("unconfirmed_set_type")
        if row["unit"] not in ("kg", "lb"):
            issues.add("unit")
        for name in ("set", "reps"):
            if not re.fullmatch(r"[0-9]+", row[name]) or (name == "set" and int(row[name]) < 1):
                issues.add(name)
        for name in ("weight", "rpe", "distance_km", "seconds"):
            value = row[name]
            if not value and name != "weight":
                continue
            try:
                if not re.fullmatch(r"-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value) or not Decimal(value).is_finite() or Decimal(value) < 0:
                    issues.add(name)
            except InvalidOperation:
                issues.add(name)
        if row["set"].isdigit():
            indices.setdefault((row["start_time"], row["exercise_id"]), []).append(int(row["set"]))
    if starts != sorted(starts):
        issues.add("workout_order")
    for slots in indices.values():
        # Exact duplicates may repeat a slot; they are numeric-trap inputs for D5.
        if slots != sorted(slots) or sorted(set(slots)) != list(range(1, max(slots) + 1)):
            issues.add("set_indices")
    return sorted(issues)


def authorized_source(source: SourceDeclaration, *, public_fixture: bool, confirmed: bool):
    source.validate_operator(public_fixture=public_fixture, confirmed=confirmed)
    data = Path(source.path).read_bytes()  # Explicitly selected by the private human operator.
    if digest(data) != source.sha256:
        raise WorkflowError("Selected source does not match the operator's pinned source hash")
    columns, rows = read_csv(data)
    return data, columns, rows


def source_index(source: SourceDeclaration, *, public_fixture: bool, confirmed: bool) -> dict:
    _, columns, rows = authorized_source(source, public_fixture=public_fixture, confirmed=confirmed)
    return {"source_log_id": source.source_log_id, "source_sha256": source.sha256,
            "public_synthetic_fixture_only": public_fixture,
            "consent_and_anonymization": "operator declarations only; not established by software",
            "columns": columns, "rows": [{"row_id": index, "row_sha256": digest(encode(row)),
                                          "date": row["date"], "source_exercise_id": row["exercise_id"]}
                                         for index, row in enumerate(rows, 1)]}


def ingest(data: bytes, mappings: dict[str, str]) -> dict:
    """Previously authorized D5 runtime imports only; no source inspection/oracle."""
    from src.ingest.errors import IngestError
    from src.ingest.pipeline import ingest_workout_log
    from src.ingest.store import open_store

    with TemporaryDirectory(prefix="fi8-public-runtime-") as temporary:
        path = Path(temporary) / "scenario.csv"
        path.write_bytes(data)
        store = open_store(Path(temporary) / "scenario.duckdb")
        try:
            matcher = mappings.get
            try:
                first = ingest_workout_log(path, store=store, matcher=matcher, log_id="tier1-validation")
                second = ingest_workout_log(path, store=store, matcher=matcher, log_id="tier1-validation")
            except IngestError as exc:
                return {"status": "unreadable", "error_type": type(exc).__name__, "numerical_indicators_executed": False}
            if second.counts["sets_added"] != 0:
                raise WorkflowError("D5 re-ingestion is not idempotent")
            return {"status": "ok", "counts": dict(first.counts), "flags": sorted(flag.code for flag in first.flags),
                    "unmatched_names_count": len(first.unmatched_names), "canonical_sets": len(store.get_sets(first.log_id)),
                    "reingestion_added": second.counts["sets_added"], "numerical_indicators_executed": False}
        finally:
            store.close()


def prepare(
    source: SourceDeclaration, recipe: EditRecipe, *, public_fixture: bool, confirmed: bool,
    _source_snapshot: bytes | None = None, _ingestion_snapshot: dict | None = None, _commit: str | None = None,
) -> dict[str, bytes]:
    if _source_snapshot is None:
        source_data, columns, original = authorized_source(source, public_fixture=public_fixture, confirmed=confirmed)
    else:
        source.validate_operator(public_fixture=public_fixture, confirmed=confirmed)
        source_data = _source_snapshot
        if digest(source_data) != source.sha256:
            raise WorkflowError("Sealed source snapshot hash mismatch")
        columns, original = read_csv(source_data)
    if recipe.source_log_id != source.source_log_id:
        raise WorkflowError("Recipe/source identity mismatch")
    if recipe.message and not recipe.message_human_written:
        raise WorkflowError("Supplied scenario message requires an explicit human-authorship declaration")
    if recipe.start_date and recipe.end_date and recipe.start_date > recipe.end_date:
        raise WorkflowError("Invalid date-window order")
    working = [(i, dict(row)) for i, row in enumerate(original, 1)]
    removed_by_window = []
    if recipe.start_date or recipe.end_date:
        retained = []
        for row_id, row in working:
            # Selection reads only the supplied local calendar date, never the clock.
            datetime.strptime(row["date"], "%Y-%m-%d")
            inside = (recipe.start_date is None or row["date"] >= recipe.start_date) and (recipe.end_date is None or row["date"] <= recipe.end_date)
            if inside:
                retained.append((row_id, row))
            else:
                removed_by_window.append({"row_id": row_id, "row_sha256": digest(encode(row))})
        working = retained
    audit = []
    for number, edit in enumerate(recipe.edits, 1):
        if edit.operation == "add":
            if edit.row_id is not None or edit.expected_row_sha256 is not None or edit.changes is not None or edit.added_row is None or set(edit.added_row) != set(columns):
                raise WorkflowError("Added rows must supply every source column explicitly")
            if any(edit.added_row.get(name) for name in NOTE_COLUMNS) and not edit.notes_human_written:
                raise WorkflowError("Added note text requires human-authorship declaration")
            positions = [i for i, (row_id, _) in enumerate(working) if row_id == edit.after_row_id]
            if edit.after_row_id is not None and not positions:
                raise WorkflowError("Addition anchor is not in the selected rows")
            position = positions[0] + 1 if positions else 0
            working.insert(position, (f"addition-{number}", dict(edit.added_row)))
        else:
            positions = [i for i, (row_id, _) in enumerate(working) if row_id == edit.row_id]
            if edit.row_id is None or not positions or edit.after_row_id is not None or edit.added_row is not None:
                raise WorkflowError("Edit targets a missing row or has incompatible fields")
            position = positions[0]
            row_id, row = working[position]
            if digest(encode(row)) != edit.expected_row_sha256:
                raise WorkflowError("Row changed or index/hash is wrong; no edits guessed")
            if edit.operation == "remove":
                if edit.changes is not None:
                    raise WorkflowError("Removal cannot supply updates")
                working.pop(position)
            else:
                if not edit.changes or not set(edit.changes) <= set(columns):
                    raise WorkflowError("Update needs explicit existing source columns")
                if any(edit.changes.get(name) for name in NOTE_COLUMNS) and not edit.notes_human_written:
                    raise WorkflowError("Updated note text requires human-authorship declaration")
                working[position] = (row_id, {**row, **edit.changes})
        audit.append(edit.to_dict())
    rows = [row for _, row in working]
    output = serialize(columns, rows)
    issues = structure_issues(columns, rows)
    ingestion = ingest(output, source.exercise_mappings) if _ingestion_snapshot is None else _ingestion_snapshot
    if recipe.validation_expectation == "ingestible" and (issues or ingestion["status"] != "ok"):
        raise WorkflowError("Output fails D2/D5; fix the explicit recipe rather than repair rows automatically")
    if recipe.validation_expectation == "unreadable" and ingestion["status"] != "unreadable":
        raise WorkflowError("An intended unreadable case must actually be rejected by D5")
    input_record = {"message": recipe.message, "as_of": recipe.as_of, "bodyweight_kg": recipe.bodyweight_kg,
                    "exercise_mappings": source.exercise_mappings}
    files = {
        "source.csv": source_data, "source-declaration.json": encode(source.to_dict()), "recipe.json": encode(recipe.to_dict()),
        "scenario.csv": output, "input.json": encode(input_record),
        "preparation.json": encode({"scenario_id": recipe.scenario_id, "source_log_id": source.source_log_id,
            "cluster_id": source.cluster_id, "public_synthetic_fixture_only": public_fixture,
            "preparation_commit": _commit or checkout_commit(),
            "source_sha256": source.sha256, "csv_sha256": digest(output), "structure_issues": issues, "ingestion": ingestion,
            "window_removed": removed_by_window, "manual_edits": audit,
            "consent_and_anonymization": "operator-reported; software does not establish either",
            "notes": "exact supplied cell strings; no text generation or paraphrase", "human_annotation": "not assigned"}),
    }
    files["case-manifest.json"] = encode({"format": "tier1-prepared-v1", "artifact_sha256": inventory(files)})
    return files


def validate_prepared(directory: Path, *, public_fixture: bool, rerun_ingest: bool = True, _commit: str | None = None):
    manifest = decode((directory / "case-manifest.json").read_bytes())
    if not isinstance(manifest, dict) or set(manifest) != {"format", "artifact_sha256"} or manifest["format"] != "tier1-prepared-v1":
        raise WorkflowError("Invalid prepared-case manifest")
    files = check_files(directory, manifest["artifact_sha256"], CASE_FILES)
    source = SourceDeclaration.model_validate(decode(files["source-declaration.json"]))
    recipe = EditRecipe.model_validate(decode(files["recipe.json"]))
    source.validate_operator(public_fixture=public_fixture, confirmed=True)
    report = decode(files["preparation.json"])
    if report["public_synthetic_fixture_only"] is not public_fixture or digest(files["source.csv"]) != source.sha256 or report["source_sha256"] != source.sha256 or digest(files["scenario.csv"]) != report["csv_sha256"]:
        raise WorkflowError("Prepared source/output binding mismatch")
    if (report["scenario_id"], report["source_log_id"], report["cluster_id"]) != (recipe.scenario_id, source.source_log_id, source.cluster_id):
        raise WorkflowError("Prepared case/source-lifter identity mismatch")
    expected_input = {"message": recipe.message, "as_of": recipe.as_of, "bodyweight_kg": recipe.bodyweight_kg,
                      "exercise_mappings": source.exercise_mappings}
    if decode(files["input.json"]) != expected_input:
        raise WorkflowError("Scenario input context is not bound to the explicit human recipe")
    rebuilt = prepare(source, recipe, public_fixture=public_fixture, confirmed=True, _source_snapshot=files["source.csv"],
                      _ingestion_snapshot=None if rerun_ingest else report["ingestion"], _commit=_commit)
    if any(rebuilt[name] != data for name, data in files.items()):
        raise WorkflowError("Prepared artifact differs from explicit edit replay/D5 validation")
    return source, recipe, report, files
