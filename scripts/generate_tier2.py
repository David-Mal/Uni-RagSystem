"""Deterministic public development and private human-operated Tier 2 generation."""

import argparse
from importlib.metadata import version
from pathlib import Path
import platform
import sys
from typing import Sequence

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from src.datagen.partition import load_partition  # noqa: E402
from src.exercises.loader import exercise_ids, load_exercises  # noqa: E402
from src.sim.config import load_development_config, load_simulation_config  # noqa: E402
from src.sim.finalization import (  # noqa: E402
    contract_hashes, load_annotation_inputs, prepare_annotated_export, validate_written_export,
)
from src.sim.integration import PENDING_EVALUATION_DECISIONS, prepare_development_export  # noqa: E402
from src.sim.templates import load_template_bundle  # noqa: E402


def main(argv: Sequence[str] | None = None, *, repository_root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description="Partitioned simulator; final golden candidates require authorized human inputs.")
    parser.add_argument("--development", action="store_true", help="explicitly select non-evaluation generation")
    parser.add_argument("--n", type=int, default=150, help="scenario count; final minimum 150")
    parser.add_argument("--seed", type=int, help="first actual selected-pool seed")
    parser.add_argument("--config", type=Path, help="explicit simulation design JSON")
    parser.add_argument("--annotations", type=Path, help="explicit gate contexts and eligibility decision JSON")
    parser.add_argument("--human-templates", type=Path, help="private operator-supplied human templates/bindings JSON")
    parser.add_argument("--partition", type=Path, help="P1 manifest path; default is the shared project manifest")
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--out", type=Path, help="new output directory; no overwrites")
    destination.add_argument("--validate-batch", type=Path, help="rebuild from inputs and validate an existing batch, without writes")
    args = parser.parse_args(argv)
    if args.n < 1:
        parser.error("--n must be positive")
    if not args.development and any(value is None for value in (args.config, args.seed, args.annotations, args.human_templates)):
        print("Final evaluation generation is blocked: --config, --seed, --annotations and --human-templates required. No output was created.", file=sys.stderr)
        for blocker in PENDING_EVALUATION_DECISIONS:
            print(f"- {blocker}", file=sys.stderr)
        return 2
    if args.config is None or args.seed is None:
        parser.error("--development requires --config and --seed")
    if not args.development and args.n < 150:
        parser.error("final generation requires at least 150 scenarios")
    if args.development and args.human_templates is not None:
        parser.error("development cannot consume golden human templates")
    if args.validate_batch is not None and args.annotations is None:
        parser.error("--validate-batch requires --annotations for independent semantic rebuilding")
    root = REPOSITORY_ROOT if repository_root is None else repository_root
    try:
        target = args.out or args.validate_batch
        if args.development and any(part.lower() in ("golden", "pilot") for part in target.resolve().parts):
            raise ValueError("development output cannot target a golden or pilot directory")
        if args.out is not None and args.out.exists():
            raise ValueError("output directory already exists; no existing files will be overwritten")
        if args.development:
            for path in (args.partition, args.annotations):
                if path and any(part.lower() in ("golden", "pilot") for part in path.resolve().parts):
                    raise ValueError("development inputs cannot be read from golden or pilot directories")
        config = load_simulation_config(args.config, pool="golden") if not args.development else load_development_config(args.config)
        partition = load_partition(args.partition or root / "data/manifests/partition.yaml")
        if args.annotations is not None:
            # Keep machine-specific information out of the byte-verified inventory.
            dependencies = " ".join(f"{name}={version(name)}" for name in ("duckdb", "pydantic", "PyYAML"))
            print(f"Runtime (informational): Python={platform.python_version()} {dependencies}")
            annotations = load_annotation_inputs(args.annotations)
            if not args.development:
                annotations.eligibility.require_final_decision()
            templates = load_template_bundle(args.human_templates) if args.human_templates else None
            exported = prepare_annotated_export(
                config, partition, annotations, n=args.n, seed=args.seed, exercises=load_exercises(),
                pool="dev" if args.development else "golden", templates=templates,
                human_operated=not args.development, source_hashes=contract_hashes(root),
            )
            if args.validate_batch is not None:
                validate_written_export(args.validate_batch, exported)
            else:
                exported.write(args.out)
            print(f"{'Validated' if args.validate_batch else 'Created'} {args.n} independently annotated {exported.summary['pool']} scenarios. "
                  "Every CSV passed D5 ingestion and idempotence checks.")
            print(f"Validated annotation quota shortfalls: {dict(exported.summary['quota_shortfalls'])}")
            print("Final golden certification is not granted: Patrick's P12 detectability check, blind audit and freeze remain required.")
            return 0
        exported = prepare_development_export(
            config.families, config.metadata, partition, config.template_bindings,
            n=args.n, seed=args.seed, known_exercise_ids=exercise_ids(), persona_ids=config.persona_ids,
        )
        exported.write(args.out)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        print(f"Simulation generation failed: {exc}", file=sys.stderr)
        return 2
    print(f"Created {args.n} DEVELOPMENT scenarios, {exported.summary['sessions']} sessions, "
          f"{exported.summary['set_rows']} set rows. Partition validation passed.")
    print("No validated evaluation ground truth. This export does not run ingestion; final annotations remain pending.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
