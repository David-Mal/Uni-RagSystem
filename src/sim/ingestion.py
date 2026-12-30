"""Authorized D5 runtime boundary. No ingest or numerical source is inspected.

Normal ingestion transitively imports only the previously authorized shared
src.tools.common.Value model; no production numerical function is called.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory

from .annotations import QualityFlag
from .indicators import IndicatorSet
from .opengym import OpenGymMetadata

TRAP_FLAGS = frozenset({"unit_mix", "implausible_rpe", "duplicate_set"})
NUMERIC_TRAPS = TRAP_FLAGS | {"failed_reps", "out_of_indicator_range_rpe"}


def _numeric_traps(rows, flags, source) -> tuple[str, ...]:
    """Plan §3.4 counts observed events. A zero load alone is normal (§9)."""
    traps = set(flags) & TRAP_FLAGS
    if any(r.failed or r.reps == 0 for r in rows):
        traps.add("failed_reps")
    if any(r["rpe"] and not 1 <= float(r["rpe"]) <= 10 for r in source):
        traps.add("out_of_indicator_range_rpe")
    return tuple(sorted(traps))


@dataclass(frozen=True)
class IngestedScenario:
    rows: tuple[IndicatorSet, ...]
    flags: tuple[QualityFlag, ...]
    numeric_traps: tuple[str, ...]
    report: Mapping


def _ingest(data: bytes, metadata: OpenGymMetadata, scenario_id: str):
    from src.ingest.errors import IngestError
    from src.ingest.pipeline import ingest_workout_log
    from src.ingest.store import open_store

    with TemporaryDirectory(prefix="fi2-d5-validation-") as temporary:
        path = Path(temporary) / "scenario.csv"
        path.write_bytes(data)
        store = open_store(Path(temporary) / "scenario.duckdb")
        try:
            try:
                first = ingest_workout_log(path, store=store, matcher=metadata.match_exercise, log_id=scenario_id)
                second = ingest_workout_log(path, store=store, matcher=metadata.match_exercise, log_id=scenario_id)
            except IngestError as exc:
                raise ValueError(f"D5 rejected scenario {scenario_id}: {exc}") from exc
            if second.counts["sets_added"] != 0:
                raise ValueError("D5 re-ingestion was not idempotent")
            rows = tuple(sorted((IndicatorSet(
                r.set_id, r.workout_ts, r.exercise_id, r.weight_kg, r.reps, r.rpe,
                r.set_type.value, r.failed, r.exercise_name_raw,
            ) for r in store.get_sets(first.log_id)), key=lambda r: (r.at, r.exercise_id or "", r.set_id)))
            if not rows:
                raise ValueError("final scenario has no canonical sets")
            return rows, tuple(QualityFlag(f.code) for f in first.flags), {
                "counts": dict(first.counts), "unmatched_names": list(first.unmatched_names),
                "flags": sorted(f.code for f in first.flags), "reingestion_sets_added": second.counts["sets_added"],
            }
        finally:
            store.close()


def validate_ingestion(
    data: bytes, metadata: OpenGymMetadata, scenario_id: str, *, allowed: frozenset[str] | None = None,
) -> IngestedScenario:
    """Validate the actual serialized bytes and retain normalized canonical rows.

    D5 exposes log-level flags without structured exercise IDs. Under a gate
    restriction, re-ingest ONLY the allowed source rows to establish flag scope;
    never infer scope by parsing a flag's human-readable detail string.
    """
    rows, flags, report = _ingest(data, metadata, scenario_id)
    if report["unmatched_names"]:
        raise ValueError("final generation requires all source names to resolve through explicit D7 bindings")
    source = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    if allowed is not None:
        filtered = [r for r in source if metadata.match_exercise(r["exercise"]) in allowed]
        if filtered:
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(stream, fieldnames=list(source[0]), lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(filtered)
            _, scoped_flags, scoped_report = _ingest(stream.getvalue().encode("utf-8-sig"), metadata, scenario_id + "-scope")
            flags = tuple(QualityFlag(f.code, gate_scoped=True) for f in scoped_flags)
            report["gate_scoped_flags"] = scoped_report["flags"]
        else:
            flags = ()
            report["gate_scoped_flags"] = []
    return IngestedScenario(rows, flags, _numeric_traps(rows, report["flags"], source), report)
