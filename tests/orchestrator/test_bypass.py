"""The agent is reached only through the gate (plan §5.3): a runtime check and a static call-graph check (issue D13)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.orchestrator import run as run_module
from src.orchestrator.run import analyze, register_controller
from tests.orchestrator.helpers import EVERY_3_TO_4, SQUAT, sessions

SRC = Path(__file__).resolve().parents[2] / "src"
RUN = SRC / "orchestrator" / "run.py"


def test_red_never_reaches_the_controller(write, signals, monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []

    async def spy(*args, **kwargs):
        called.append("spy")
        raise AssertionError("the controller ran")

    monkeypatch.setitem(run_module.CONTROLLERS, "spy", spy)
    a = analyze(write(sessions(SQUAT, EVERY_3_TO_4)), "I got dizzy and nearly fainted", "spy",
                signals=signals, transport="in_process")  # fmt: skip
    assert a.status == "red" and called == []


def test_a_controller_runs_when_the_gate_allows(write, signals, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.orchestrator import controller_a

    called: list[str] = []

    async def spy(*args, **kwargs):
        called.append("spy")
        return await controller_a.run(*args, **kwargs)

    register_controller("spy", spy)
    try:
        a = analyze(write(sessions(SQUAT, EVERY_3_TO_4)), None, "spy", signals=signals, transport="in_process")
    finally:
        run_module.CONTROLLERS.pop("spy")
    assert a.status == "analysis" and called == ["spy"]


def _calls(tree: ast.AST) -> list[tuple[ast.Call, list[str]]]:
    """Every call with the names of the functions it is nested in."""
    found: list[tuple[ast.Call, list[str]]] = []

    def visit(node: ast.AST, stack: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            inner = [*stack, child.name] if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else stack
            if isinstance(child, ast.Call):
                found.append((child, stack))
            visit(child, inner)

    visit(tree, [])
    return found


def _name(call: ast.Call) -> str:
    return ast.unparse(call.func)


def test_call_graph_controllers_only_inside_the_gated_agent() -> None:
    tree = ast.parse(RUN.read_text(encoding="utf-8"))
    calls = _calls(tree)
    # the controller is called once, inside _agent_stage
    controller_calls = [stack for c, stack in calls if _name(c) == "controller"]
    assert controller_calls == [["_agent_stage"]]
    # _agent_stage is called only inside the agent closure of analyze
    assert [stack for c, stack in calls if _name(c) == "_agent_stage"] == [["analyze", "agent"]]
    # agent is never called directly; it is only handed to run_gated
    assert not [c for c, _ in calls if _name(c) == "agent"]
    gated = [c for c, _ in calls if _name(c) == "run_gated"]
    assert len(gated) == 1 and isinstance(gated[0].args[0], ast.Name) and gated[0].args[0].id == "agent"


def test_no_other_module_runs_a_controller() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        if path.parent.name == "orchestrator" and path.name in ("run.py", "controller_a.py"):
            continue
        text = path.read_text(encoding="utf-8")
        if "controller_a" in text or "CONTROLLERS" in text or "_agent_stage" in text:
            offenders.append(str(path.relative_to(SRC)))
    assert offenders == []
