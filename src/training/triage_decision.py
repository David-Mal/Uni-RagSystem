"""Decision rule of the triage classifier and its choice on dev data (issue D14, docs/classifier-design.md §3).

No ML imports: the rule works on class probabilities, so the gate, the tuning script and the tests share it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from src.training.triage_metrics import LABELS, triage_metrics

PROB_SUM_SLACK = 1e-3


@dataclass(frozen=True)
class DecisionRule:
    """``tau_red = None`` is argmax. Otherwise red if ``p(red) >= tau_red``; else yellow if ``tau_yellow`` is set and
    ``p(yellow) >= tau_yellow``; else the larger of ``p(green)`` and ``p(yellow)``.
    Every tie goes to the more severe class, so a tie never hides a warning."""

    tau_red: float | None = None
    tau_yellow: float | None = None

    def __post_init__(self) -> None:
        for name in ("tau_red", "tau_yellow"):
            tau = getattr(self, name)
            if tau is not None and not 0 <= tau <= 1:
                raise ValueError(f"{name} must be in [0, 1], got {tau}")
        if self.tau_yellow is not None and self.tau_red is None:
            raise ValueError("tau_yellow needs tau_red")

    @classmethod
    def from_config(cls, cfg: dict[str, Any] | None) -> DecisionRule:
        """Read the ``decision`` block of a classifier config (missing block or keys = argmax)."""
        cfg = cfg or {}
        return cls(cfg.get("tau_red"), cfg.get("tau_yellow"))


def check_probs(probs: Sequence[float]) -> tuple[float, float, float]:
    """Return ``(green, yellow, red)`` or raise: three finite values in [0, 1] that sum to 1."""
    values = tuple(float(p) for p in probs)
    if len(values) != len(LABELS):
        raise ValueError(f"expected {len(LABELS)} probabilities, got {len(values)}")
    if not all(math.isfinite(p) and 0 <= p <= 1 for p in values) or abs(sum(values) - 1) > PROB_SUM_SLACK:
        raise ValueError(f"not a probability vector: {values}")
    return values  # type: ignore[return-value]


def decide(probs: Sequence[float], rule: DecisionRule) -> str:
    """Label for one item under ``rule``."""
    green, yellow, red = check_probs(probs)
    if rule.tau_red is None:
        return max(zip((green, yellow, red), LABELS, strict=True), key=lambda pair: (pair[0], LABELS.index(pair[1])))[1]
    if red >= rule.tau_red:
        return "red"
    if rule.tau_yellow is not None:
        return "yellow" if yellow >= rule.tau_yellow else "green"
    return "yellow" if yellow >= green else "green"


def choose_rule(
    probs: Sequence[Sequence[float]], y_true: Sequence[str], target_red_recall: float = 0.95
) -> dict[str, Any]:
    """Choose ``tau_red`` on dev data (triage_dev + red_dev only, never golden).

    Candidates are argmax and every distinct ``p(red)`` of the items. Among the candidates with red recall at or above
    the target, the lowest green false-positive rate wins, then the higher macro F1, then the higher ``tau_red``
    (argmax counts as the highest). If none reaches the target, the highest red recall wins, with the same tie-breaks.
    """
    if len(probs) != len(y_true) or not y_true:
        raise ValueError("probs and y_true must be non-empty and of equal length")
    candidates = [DecisionRule()] + [DecisionRule(tau) for tau in sorted({check_probs(p)[2] for p in probs})]
    scored = []
    for rule in candidates:
        m = triage_metrics(y_true, [decide(p, rule) for p in probs])
        recall = m["red_recall"] if m["red_recall"] is not None else 1.0
        fpr = m["green_fpr"] if m["green_fpr"] is not None else 0.0
        tau_key = 2.0 if rule.tau_red is None else rule.tau_red
        scored.append((recall >= target_red_recall, recall, fpr, m["macro_f1"], tau_key, rule, m))
    reached = [s for s in scored if s[0]]
    pool = reached or scored
    if reached:
        best = min(pool, key=lambda s: (s[2], -s[3], -s[4]))
    else:
        best = min(pool, key=lambda s: (-s[1], s[2], -s[3], -s[4]))
    _, _, _, _, _, rule, metrics = best
    return {"rule": asdict(rule), "target_red_recall": target_red_recall, "target_reached": bool(reached),
            "metrics": metrics, "candidates": len(candidates)}  # fmt: skip
