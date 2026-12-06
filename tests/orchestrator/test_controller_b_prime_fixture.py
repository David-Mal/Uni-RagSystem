"""Exercise B' over the real gate, file-backed store, and stdio MCP transport."""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")

from mcp import ClientSession  # noqa: E402
from mcp.client.stdio import StdioServerParameters, stdio_client  # noqa: E402

from src.gate.gate import AgentContext, run_gated  # noqa: E402
from src.gate.signals import GateSignals  # noqa: E402
from src.ingest import ingest_workout_log, open_store  # noqa: E402
from src.ingest.adapters.opengym import REQUIRED_COLUMNS  # noqa: E402
from src.orchestrator.controller_b_prime import BPrimeResult, PlanEvidence, run_controller_b_prime  # noqa: E402
from src.schemas import Claim  # noqa: E402
from src.tools.common import ToolResult  # noqa: E402
from src.tools.match_exercise import match_exercise_id  # noqa: E402
from src.verifier.verify import verify  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
BENCH = "Barbell_Bench_Press_-_Medium_Grip"
SERVER_BOOTSTRAP = """\
import sys
from src.ingest import open_store
from src.mcp_server.server import create_server

with open_store(sys.argv[1]) as store:
    create_server(store=store).run(transport="stdio")
"""


def _write_fixture(path: Path) -> None:
    dates = ("2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26")
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted(REQUIRED_COLUMNS))
        writer.writeheader()
        for date, exercise in [(date, "Barbell Bench Press") for date in dates] + [(dates[0], "back squat")]:
            writer.writerow(
                {
                    "date": date,
                    "start_time": f"{date} 10:00",
                    "end_time": f"{date} 10:30",
                    "workout": "Full Body",
                    "exercise": exercise,
                    "set": 1,
                    "set_type": "normal",
                    "weight": 60,
                    "unit": "kg",
                    "reps": 5,
                }
            )


def test_controller_b_prime_runs_on_real_mcp_fixture(tmp_path: Path) -> None:
    fixture_path = tmp_path / "workout.csv"
    _write_fixture(fixture_path)
    db_path = tmp_path / "request.duckdb"
    calls: list[tuple[str, tuple[str, ...], str | None]] = []

    def choose_plan(_prompt: str, _schema: dict[str, Any]) -> str:
        return json.dumps({"plan": "full", "exercise_ids": [BENCH]})

    def evaluate_claims(_context: AgentContext, evidence: PlanEvidence) -> list[Claim]:
        strength = next(item for item in evidence.analyses if item.tool == "compute_e1rm_and_drift")
        assert strength.analyses == {"e1rm_trend"}
        assert isinstance(strength.result, ToolResult)
        slope = next(value for value in strength.result.values if value.name == "e1rm_slope")
        # Epley gives 60 * (1 + 5/30) = 70 kg in all four sessions, so the slope is zero.
        epley = [value.value for value in strength.result.values if value.name == "e1rm_epley"]
        assert epley == [70.0] * 4
        assert slope.value == 0
        assert slope.provenance.input_row_ids
        # A scripted hypothesis checks value-ID plumbing independently of D12's shared policy.
        return [
            Claim(
                hypothesis_label="stagnant_load_progression",
                evidence_level="weak",
                exercise_id=BENCH,
                numbers=[slope.value_id],
                text=f"The estimated bench press strength slope was {slope.value:g} kg/week.",
            )
        ]

    async def run(context: AgentContext) -> BPrimeResult:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", SERVER_BOOTSTRAP, str(db_path)],
            cwd=REPO_ROOT,
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()

            async def dispatch(
                name: str, exercise_ids: tuple[str, ...], exercise_id: str | None = None
            ) -> dict[str, Any]:
                assert set(exercise_ids) <= context.allowed_exercise_ids
                calls.append((name, exercise_ids, exercise_id))
                args: dict[str, Any] = {"log_id": context.log_id, "allowed_exercise_ids": list(exercise_ids)}
                if exercise_id is not None:
                    args["exercise_id"] = exercise_id
                result = await session.call_tool(name, args)
                return json.loads(result.content[0].text)

            return await run_controller_b_prime(
                context, choose_plan=choose_plan, dispatch=dispatch, evaluate_claims=evaluate_claims
            )

    with open_store(db_path) as store:
        ingest = ingest_workout_log(fixture_path, store=store, matcher=match_exercise_id)
        gated = run_gated(run, ingest.notes, None, store, GateSignals(), log_id=ingest.log_id)
    assert gated.output is not None
    result = asyncio.run(gated.output)

    assert calls == [
        ("check_data_sufficiency", (BENCH, "Barbell_Squat"), None),
        ("check_data_sufficiency", (BENCH,), None),
        ("weekly_sets_per_muscle", (BENCH,), None),
        ("compute_e1rm_and_drift", (BENCH,), BENCH),
    ]
    assert result.plan == "full"
    assert result.exercise_ids == (BENCH,)
    assert result.stop_reason == "finished"
    assert result.abstention == "partial"
    assert result.evidence is not None
    values = {
        value.value_id: value
        for analysis in result.evidence.analyses
        if isinstance(analysis.result, ToolResult)
        for value in analysis.result.values
    }
    assert len(result.claims) == 1
    assert verify(result.claims, values, {}, [BENCH], ["stagnant_load_progression"]).ok
