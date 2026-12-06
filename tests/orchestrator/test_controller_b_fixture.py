"""Exercise Controller B through the real gate and stdio MCP transport."""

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
from src.orchestrator.controller_b import ControllerBResult, run_controller_b  # noqa: E402
from src.tools.e1rm import E1rmResult  # noqa: E402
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
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted(REQUIRED_COLUMNS))
        writer.writeheader()
        for date in ("2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26"):
            writer.writerow(
                {
                    "date": date,
                    "start_time": f"{date} 10:00",
                    "end_time": f"{date} 10:30",
                    "workout": "Full Body",
                    "exercise": "Barbell Bench Press",
                    "set": 1,
                    "set_type": "normal",
                    "weight": 60,
                    "unit": "kg",
                    "reps": 5,
                }
            )


def test_controller_b_runs_on_real_mcp_fixture(tmp_path: Path) -> None:
    fixture_path = tmp_path / "workout.csv"
    _write_fixture(fixture_path)
    db_path = tmp_path / "request.duckdb"
    calls: list[str] = []
    strength: E1rmResult | None = None

    async def select_action(prompt: str, _schema: dict[str, Any]) -> str:
        if not calls:
            return json.dumps({"action": "check_data_sufficiency", "arguments": {}})
        if calls == ["check_data_sufficiency"]:
            assert "e1rm_trend" in prompt
            return json.dumps({"action": "compute_e1rm_and_drift", "arguments": {"exercise_id": BENCH}})
        assert strength is not None
        # Epley gives 60 * (1 + 5/30) = 70 kg in all four sessions, so the slope is zero.
        assert [value.value for value in strength.values if value.name == "e1rm_epley"] == [70.0] * 4
        slope = next(value for value in strength.values if value.name == "e1rm_slope")
        assert slope.value == 0
        assert slope.provenance.input_row_ids
        assert slope.value_id in prompt
        return json.dumps(
            {
                "action": "finish",
                "claims": [
                    {
                        "hypothesis_label": "stagnant_load_progression",
                        "evidence_level": "weak",
                        "exercise_id": BENCH,
                        "numbers": [slope.value_id],
                        "citations": [],
                        "text": f"The estimated bench press strength slope was {slope.value:g} kg/week.",
                    }
                ],
            }
        )

    async def run(context: AgentContext) -> ControllerBResult:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", SERVER_BOOTSTRAP, str(db_path)],
            cwd=REPO_ROOT,
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tool_schemas = {tool.name: tool.input_schema for tool in (await session.list_tools()).tools}

            async def dispatch(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
                nonlocal strength
                assert "log_id" not in arguments and "allowed_exercise_ids" not in arguments
                calls.append(name)
                response = await session.call_tool(
                    name,
                    {
                        **arguments,
                        "log_id": context.log_id,
                        "allowed_exercise_ids": sorted(context.allowed_exercise_ids),
                    },
                )
                payload = json.loads(response.content[0].text)
                if name == "compute_e1rm_and_drift":
                    strength = E1rmResult.model_validate(payload)
                return payload

            return await run_controller_b(
                context, tool_schemas=tool_schemas, select_action=select_action, dispatch=dispatch
            )

    with open_store(db_path) as store:
        ingest = ingest_workout_log(fixture_path, store=store, matcher=match_exercise_id)
        gated = run_gated(run, ingest.notes, None, store, GateSignals(), log_id=ingest.log_id)
    assert gated.output is not None
    result = asyncio.run(gated.output)

    assert calls == ["check_data_sufficiency", "compute_e1rm_and_drift"]
    assert result.stop_reason == "finished"
    assert result.abstention == "partial"
    assert len(result.claims) == 1
    assert verify(result.claims, result.values, {}, [BENCH], ["stagnant_load_progression"]).ok
