"""Opt-in Qwen fixture. In PowerShell, from the project root, run

    $env:RUN_CONTROLLER_SMOKE = "1"
    uv run --locked --group ml pytest -q -s tests/orchestrator/test_model_smoke.py

The first run downloads Qwen/Qwen3-1.7B. Set TORCH_COMPILE_DISABLE=1 on Windows without a C++ compiler.
"""

import os

import pytest

from src.orchestrator.run import analyze
from tests.orchestrator.helpers import BENCH, sessions


@pytest.mark.skipif(os.environ.get("RUN_CONTROLLER_SMOKE") != "1", reason="requires local model inference")
@pytest.mark.parametrize("controller", ["B'", "B"])
def test_base_model_on_bench_fixture(controller, write, signals) -> None:
    """Only the gate signals are scripted. Planning, MCP tools, rules and verification run locally."""
    path = write(sessions(BENCH, [0, 7, 14, 21]))
    answer = analyze(
        path, "Is my bench press strength stagnant?", controller=controller, signals=signals, transport="in_process",
    )
    print(controller, answer.stop_reason, answer.tool_calls, answer.verification, answer.text)
    assert answer.status == "analysis"
    assert answer.tool_calls[:2] == ["ingest_workout_log", "check_data_sufficiency"]
    assert answer.stop_reason in ("finished", "abstained")
    if answer.stop_reason == "finished":
        assert answer.verification == "verified" and answer.labels.hypotheses
    else:
        assert answer.labels.abstention.abstain == "full" and answer.labels.abstention.reasons
    if controller == "B'":
        assert answer.plan is not None and not answer.used_fallback
    else:
        assert answer.trace[-1].action in ("finish", "abstain")
