"""Run a controller end to end on one export and print the answer (issue D13, Week 12 demo).

Usage (from the repo root)::

    uv run --group rag --group mcp python scripts/demo.py
    uv run --group rag --group mcp python scripts/demo.py data/fixtures/opengym/david_anonymized.csv -m "why is my bench stuck?"
    uv run --group rag --group mcp python scripts/demo.py --stub-models --json
    uv run --group ml python scripts/demo.py --controller B --stub-models --json
    uv run --group ml python scripts/demo.py --controller "B'" --stub-models --json

Controllers B and B' use the local Qwen/Qwen3-1.7B base model with greedy Outlines decoding. The first run
downloads the weights. B chooses each action within the limits in configs/controller_b.yaml. B' selects
one plan from configs/controller_b_prime.yaml and uses A's rules to derive claims.

Without trained gate models every note counts as unassessed, so the fail-safe leaves its exercises out (plan §5.3).
``--stub-models`` replaces both model signals with "green" to show a full analysis; the gate rules still run. It is
for the demo only and is printed in the output.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.gate.signals import GateSignals  # noqa: E402
from src.orchestrator.run import analyze  # noqa: E402
from src.schemas import TriageLevel  # noqa: E402

DEFAULT = REPO_ROOT / "data" / "fixtures" / "opengym" / "fineas_anonymized.csv"


class _Green:
    def assess(self, text: str) -> TriageLevel:
        return TriageLevel.GREEN


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT, help="export file (default: Fineas's OpenGym)")
    parser.add_argument("-m", "--message", help="the user's message")
    parser.add_argument("--controller", default="A")
    parser.add_argument("--stub-models", action="store_true", help="demo only: both model signals say green")
    parser.add_argument("--in-process", action="store_true", help="run the tools in this process instead of stdio")
    parser.add_argument("--json", action="store_true", help="also print the labels as JSON")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles

    signals = GateSignals(_Green(), _Green()) if args.stub_models else None
    answer = analyze(args.path, args.message, args.controller, signals=signals,
                     transport="in_process" if args.in_process else "stdio")  # fmt: skip
    print(f"file: {args.path.name} | controller {answer.controller} | gate {answer.gate_level} | {answer.status}")
    if args.stub_models:
        print("(demo: model signals stubbed as green; the gate rules still ran)")
    print(f"tool calls: {', '.join(answer.tool_calls) or 'none'}\n")
    if answer.stop_reason:
        print(f"controller stop: {answer.stop_reason}")
    if answer.plan:
        print(f"selected plan: {answer.plan}" + (" (fallback)" if answer.used_fallback else ""))
    print(answer.text)
    if args.json and answer.labels is not None:
        print("\n" + answer.labels.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
