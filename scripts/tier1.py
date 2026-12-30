"""Private human-operated Fi8 workflow; no source discovery or label generation."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.tier1.common import WorkflowError, decode, encode, jsonl, require_separate_paths, write_new  # noqa: E402
from src.tier1.opengym import prepare, source_index  # noqa: E402
from src.tier1.review import accept_review, blind_package, p12_handoff  # noqa: E402
from src.tier1.schema import EditRecipe, SourceDeclaration, plan_inventory  # noqa: E402
from src.tier1.workflow import load_batch, seal_batch  # noqa: E402


def rows(path: Path, *, allow_empty: bool = False):
    data = path.read_bytes()
    return [] if allow_empty and not data.strip() else jsonl(data)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-fixtures", action="store_true", help="explicit synthetic testing, never a held-out dataset")
    parser.add_argument("--confirm-authorized", action="store_true")
    parser.add_argument("--confirm-anonymized", action="store_true")
    parser.add_argument("--confirm-consent", action="store_true", help="operator declaration, not verification by software")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan-check", help="check a human-written inventory without creating scenarios")
    plan.add_argument("--inventory", type=Path, required=True)
    plan.add_argument("--sources", type=Path, required=True)
    plan.add_argument("--draft", action="store_true", help="report planning shortfalls; not dataset completion")
    for name in ("source-index", "prepare"):
        command = commands.add_parser(name, help="explicit private source row hashes" if name == "source-index" else "apply only supplied human edits")
        command.add_argument("--source-spec", type=Path, required=True)
        if name == "prepare":
            command.add_argument("--recipe", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
    seal = commands.add_parser("seal", help="validate 60+ prepared scenarios and supplied human labels")
    for option in ("inventory", "sources", "annotations"):
        seal.add_argument("--" + option, type=Path, required=True)
    seal.add_argument("--author", required=True)
    seal.add_argument("--out", type=Path, required=True)
    validation = commands.add_parser("validate", help="replay sealed edits, rerun D5 and validate coverage")
    validation.add_argument("--batch", type=Path, required=True)
    blind = commands.add_parser("blind", help="export EVERY Tier 1 scenario for independent second labeling")
    blind.add_argument("--batch", type=Path, required=True)
    blind.add_argument("--reviewer", required=True)
    blind.add_argument("--seed", type=int, required=True)
    blind.add_argument("--out", type=Path, required=True, help="new directory containing only shareable inputs")
    blind.add_argument("--coordinator-out", type=Path, required=True, help="separate new private directory")
    review = commands.add_parser("review", help="accept all second labels and record unresolved disagreements")
    review.add_argument("--batch", type=Path, required=True)
    review.add_argument("--blind-package", type=Path, required=True)
    review.add_argument("--annotations", type=Path, required=True)
    review.add_argument("--descriptive-gate-kappa", action="store_true", help="optional scalar diagnostic, no official log threshold or multilabel metric")
    review.add_argument("--out", type=Path, required=True)
    handoff = commands.add_parser("handoff", help="package human final labels/adjudication without freezing")
    for option in ("batch", "blind-package", "review-results", "final-annotations"):
        handoff.add_argument("--" + option, type=Path, required=True)
    handoff.add_argument("--adjudications", type=Path)
    handoff.add_argument("--agreement-report", type=Path)
    handoff.add_argument("--out", type=Path, required=True)
    for command in (review, handoff):
        command.add_argument("--coordinator", type=Path, required=True, help="private directory from --coordinator-out")
    args = parser.parse_args(argv)
    try:
        if args.command == "blind":
            require_separate_paths(args.out, args.coordinator_out, args.batch)
            require_separate_paths(args.batch, args.coordinator_out)
            if args.coordinator_out.exists():
                raise WorkflowError("Coordinator directory already exists")
        if args.command in ("review", "handoff"):
            require_separate_paths(args.blind_package, args.out, args.coordinator, args.batch)
        if hasattr(args, "out") and args.out.exists():
            raise WorkflowError("Output exists; preserve the earlier round and use a new directory")
        confirmed = args.confirm_authorized and args.confirm_anonymized and args.confirm_consent
        fixture = args.public_fixtures
        if args.command == "plan-check":
            sources = [SourceDeclaration.model_validate(row) for row in rows(args.sources)]
            plans = plan_inventory(rows(args.inventory), sources, complete=False)
            if not args.draft and len(plans) < 60:
                raise WorkflowError("At least 60 Tier 1 scenarios must be planned")
            print(encode({"tier": 1, "planned": len(plans), "remaining_to_60": max(0, 60 - len(plans)),
                          "intent_only": True, "actual_annotations_or_consent_verified": False}).decode(), end="")
            return 0
        if args.command in ("source-index", "prepare"):
            source = SourceDeclaration.model_validate(decode(args.source_spec.read_bytes()))
            if args.command == "source-index":
                files = {"source-index.json": encode(source_index(source, public_fixture=fixture, confirmed=confirmed))}
            else:
                files = prepare(source, EditRecipe.model_validate(decode(args.recipe.read_bytes())), public_fixture=fixture, confirmed=confirmed)
        elif args.command == "seal":
            data = args.annotations.read_bytes()
            files = seal_batch(rows(args.inventory), [SourceDeclaration.model_validate(row) for row in rows(args.sources)],
                               jsonl(data), data, author=args.author, public_fixture=fixture)
        elif args.command == "validate":
            *_, report = load_batch(args.batch, public_fixture=fixture, rerun_ingest=True)
            print(encode(report).decode(), end="")
            return 0
        elif args.command == "blind":
            package = blind_package(args.batch, reviewer=args.reviewer, seed=args.seed, public_fixture=fixture)
            write_new(args.coordinator_out, {"coordinator.json": package.coordinator}, public_fixture=fixture)
            files = package.shared
        elif args.command == "review":
            data = args.annotations.read_bytes()
            files = accept_review(args.batch, args.blind_package, args.coordinator, jsonl(data), data, public_fixture=fixture,
                                  descriptive_gate_kappa=args.descriptive_gate_kappa)
        else:
            files = p12_handoff(args.batch, args.blind_package, args.coordinator, args.review_results, rows(args.final_annotations),
                                rows(args.adjudications, allow_empty=True) if args.adjudications else [], public_fixture=fixture,
                                agreement_report=args.agreement_report.read_bytes() if args.agreement_report else None)
        write_new(args.out, files, public_fixture=fixture)
        print("Prepared public synthetic test artifacts only." if fixture else
              "Prepared private Tier 1 artifacts. Consent, label truth, independent review and freeze remain human responsibilities.")
        return 0
    except (ValueError, TypeError, KeyError, OSError, UnicodeError, RecursionError, OverflowError) as exc:
        message = str(exc) if isinstance(exc, WorkflowError) else "invalid input/contract or inaccessible file; no dataset completion claimed"
        print("Tier 1 workflow failed: " + message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
