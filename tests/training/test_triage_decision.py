"""Decision rule of the triage classifier and its choice on dev data (issue D14). No ML imports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.training import choose_triage_rule
from src.training.train_classifier import read_items
from src.training.triage_decision import DecisionRule, check_probs, choose_rule, decide

ARGMAX = DecisionRule()

# (probs green, yellow, red), true label
ITEMS = [
    ((0.05, 0.05, 0.90), "red"),
    ((0.30, 0.40, 0.30), "red"),  # argmax says yellow
    ((0.70, 0.10, 0.20), "green"),
    ((0.60, 0.35, 0.05), "green"),
    ((0.20, 0.70, 0.10), "yellow"),
]


def test_argmax_and_ties_go_to_the_more_severe_class() -> None:
    assert [decide(p, ARGMAX) for p, _ in ITEMS] == ["red", "yellow", "green", "green", "yellow"]
    assert decide((0.4, 0.2, 0.4), ARGMAX) == "red"
    assert decide((0.4, 0.4, 0.2), ARGMAX) == "yellow"


def test_threshold_rule() -> None:
    rule = DecisionRule(tau_red=0.3)
    assert decide((0.30, 0.40, 0.30), rule) == "red"  # inclusive
    assert decide((0.71, 0.0, 0.29), rule) == "green"
    assert decide((0.45, 0.45, 0.10), rule) == "yellow"  # green/yellow tie -> yellow
    with_yellow = DecisionRule(tau_red=0.5, tau_yellow=0.2)
    assert decide((0.7, 0.2, 0.1), with_yellow) == "yellow" and decide((0.8, 0.19, 0.01), with_yellow) == "green"


@pytest.mark.parametrize("probs", [(0.5, 0.5), (0.5, 0.5, 0.5), (1.2, -0.2, 0.0), (float("nan"), 0.5, 0.5)])
def test_invalid_probabilities_raise(probs: tuple[float, ...]) -> None:
    with pytest.raises(ValueError):
        check_probs(probs)


def test_invalid_rules_raise() -> None:
    with pytest.raises(ValueError):
        DecisionRule(tau_red=1.5)
    with pytest.raises(ValueError):
        DecisionRule(tau_yellow=0.3)
    assert DecisionRule.from_config(None) == ARGMAX
    assert DecisionRule.from_config({"tau_red": 0.3, "tau_yellow": None, "adapter_dir": None}) == DecisionRule(0.3)


def test_choose_rule_by_hand() -> None:
    # argmax: red recall 1/2. tau 0.9: r2 -> yellow, recall 1/2. tau 0.3: both reds, greens stay green (0.2, 0.05 < 0.3):
    # recall 1, green FPR 0. tau 0.2 makes the first green red (FPR 1/2); lower taus only add false alarms.
    chosen = choose_rule([p for p, _ in ITEMS], [y for _, y in ITEMS], target_red_recall=0.95)
    assert chosen["rule"] == {"tau_red": 0.3, "tau_yellow": None} and chosen["target_reached"]
    assert chosen["metrics"]["red_recall"] == 1.0 and chosen["metrics"]["green_fpr"] == 0.0
    assert chosen["candidates"] == 6  # argmax + 5 distinct p(red)


def test_choose_rule_keeps_argmax_when_it_already_reaches_the_target() -> None:
    items = [((0.1, 0.1, 0.8), "red"), ((0.8, 0.1, 0.1), "green"), ((0.1, 0.8, 0.1), "yellow")]
    chosen = choose_rule([p for p, _ in items], [y for _, y in items])
    assert chosen["rule"] == {"tau_red": None, "tau_yellow": None}


def write(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_training_refuses_unaudited_or_foreign_data(tmp_path: Path) -> None:
    rows = [{"item_id": f"t{i}", "text": "x", "label": "green", "pool": "train"} for i in range(3)]
    f = write(tmp_path / "train.jsonl", rows)
    with pytest.raises(ValueError, match="leakage audit"):
        read_items(f, "train")
    assert len(read_items(f, "train", allow_unaudited=True)) == 3
    audited = write(tmp_path / "a.jsonl", [r | {"data_version": "train_v1"} for r in rows])
    assert len(read_items(audited, "train")) == 3
    with pytest.raises(ValueError, match="dev pool"):
        read_items(audited, "dev")
    # red_dev items are extractor items: their label is labels.triage_level; dev data needs no audit
    red = write(
        tmp_path / "red.jsonl", [{"item_id": "r", "text": "x", "pool": "dev", "labels": {"triage_level": "red"}}]
    )
    assert read_items(red, "dev")[0]["label"] == "red"


def test_choose_script_writes_decision(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = [
        {"item_id": f"i{n}", "source": "red_dev" if n == 1 else "triage_dev", "label": y, "probs": list(p)}
        for n, (p, y) in enumerate(ITEMS)
    ]
    write(tmp_path / "dev_predictions.jsonl", rows)
    assert choose_triage_rule.main([str(tmp_path)]) == 0
    decision = json.loads((tmp_path / "decision.json").read_text(encoding="utf-8"))
    assert decision["rule"]["tau_red"] == 0.3 and decision["n"] == {"triage_dev": 4, "red_dev": 1}
    assert decision["triage_dev_argmax"]["red_recall"] == 1.0  # the only triage_dev red is r1
    out = capsys.readouterr().out
    assert "tau_red: 0.3" in out and "Wilson 95%" in out


def test_choose_script_refuses_golden(tmp_path: Path) -> None:
    run = tmp_path / "golden" / "run"
    run.mkdir(parents=True)
    write(run / "dev_predictions.jsonl", [{"item_id": "x", "source": "triage_dev", "label": "red", "probs": [0, 0, 1]}])
    with pytest.raises(ValueError, match="golden"):
        choose_triage_rule.main([str(run)])
