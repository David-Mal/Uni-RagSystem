"""Checkpoint cases use synthetic inputs and the public Controller A interface."""

import json
import socket
from unittest.mock import Mock

import pytest

from scripts import demo
from src.gate.messages import RED_REFERRAL
from src.orchestrator.run import Answer


@pytest.mark.parametrize("case", ["green", "yellow", "red"])
def test_case_offline(case, monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)

    def offline(*args, **kwargs):
        pytest.fail("Demo attempted an outbound connection")

    # Windows asyncio creates its wakeup socket pair over loopback.
    connect = socket.socket.connect

    def local_only(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            offline()
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    assert demo.main(["--case", case, "--in-process", "--json"]) == 0
    output = capsys.readouterr().out
    assert f"gate {case} |" in output
    if case == "red":
        assert "No analysis tools called." in output
        assert output.strip().endswith(RED_REFERRAL)
        assert "hypotheses" not in output and "supported:" not in output
        return

    assert "model signals stubbed as green" in output
    labels = json.loads(output[output.index("{"):])
    supported = {h["exercise_id"] for h in labels["hypotheses"] if h["evidence_level"] == "supported"}
    assert "Barbell_Bench_Press_-_Medium_Grip" in supported
    if case == "yellow":
        assert "Left out of this analysis:" in output and "Squat" in output
        assert all(h["exercise_id"] != "Barbell_Squat" for h in labels["hypotheses"])
    else:
        assert "Barbell_Squat" in supported


@pytest.mark.parametrize("extra", [["other.csv"], ["-m", "override"], ["--stub-models"]])
def test_case_rejects_overrides(extra):
    with pytest.raises(SystemExit) as exc:
        demo.main(["--case", "green", *extra])
    assert exc.value.code == 2


def test_legacy_defaults_and_options(monkeypatch):
    analyze = Mock(return_value=Answer(status="red", controller="A", text=RED_REFERRAL))
    monkeypatch.setattr(demo, "analyze", analyze)
    assert demo.main([]) == 0
    analyze.assert_called_once_with(demo.DEFAULT, None, "A", signals=None, transport="stdio")
    path = demo.DEMO / "green.csv"
    assert demo.main([str(path), "-m", "example", "--stub-models", "--in-process"]) == 0
    assert analyze.call_args.args == (path, "example", "A")
    assert analyze.call_args.kwargs["signals"] is not None
    assert analyze.call_args.kwargs["transport"] == "in_process"
