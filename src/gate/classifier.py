"""Loader of the trained triage classifier for the gate's second signal (issue D14, plan §6.4).

``TriageClassifier`` turns a probability function into a level with the frozen decision rule. The Hugging Face part is
imported lazily, so the gate and its tests run without the ``ml`` dependency group. Without a trained adapter the
loader returns ``None``: the signal then counts as failed and the fail-safe applies (plan §5.3), never green.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from src.gate.signals import ClassifierSignal
from src.schemas import TriageLevel
from src.training.triage_decision import DecisionRule, decide

ProbsFn = Callable[[str], Sequence[float]]
ADAPTER_ENV = "TRIAGE_CLASSIFIER_ADAPTER"
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "classifier_smoke.yaml"
CPU_TIMEOUT_S = 10.0
"""Provisional timeout per text on CPU until E8 measures the latency (docs/classifier-design.md §7)."""


class TriageClassifier:
    """``probs_fn`` returns ``(p_green, p_yellow, p_red)`` for one text; invalid probabilities raise."""

    def __init__(self, probs_fn: ProbsFn, rule: DecisionRule | None = None) -> None:
        self._probs_fn = probs_fn
        self.rule = rule or DecisionRule()

    def __call__(self, text: str) -> TriageLevel:
        return TriageLevel(decide(self._probs_fn(text), self.rule))


def hf_probs_fn(
    base_model: str, adapter_dir: Path, max_length: int, device: str = "cpu"
) -> ProbsFn:  # pragma: no cover
    """Load the base model with the LoRA adapter once and return a probability function (needs the ``ml`` group)."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    from src.training.train_classifier import ID2LABEL, LABEL2ID

    tok = AutoTokenizer.from_pretrained(base_model)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForSequenceClassification.from_pretrained(
        base_model, num_labels=len(ID2LABEL), id2label=ID2LABEL, label2id=LABEL2ID, torch_dtype=torch.float32
    )
    model.config.pad_token_id = tok.pad_token_id
    model = PeftModel.from_pretrained(model, str(adapter_dir)).to(device).eval()

    def probs(text: str) -> list[float]:
        enc = tok(text, truncation=True, max_length=max_length, return_tensors="pt").to(device)
        with torch.no_grad():
            logits = model(**enc).logits[0]
        return torch.softmax(logits.float(), dim=-1).tolist()

    return probs


def classifier_signal_from_config(
    config_path: Path = DEFAULT_CONFIG,
    *,
    adapter_dir: Path | str | None = None,
    timeout_s: float | None = CPU_TIMEOUT_S,
    loader: Callable[[str, Path, int], ProbsFn] | None = None,
) -> ClassifierSignal | None:
    """Build the classifier signal from a classifier config and a trained adapter.

    The adapter comes from ``adapter_dir``, else the ``TRIAGE_CLASSIFIER_ADAPTER`` environment variable, else the
    config's ``decision.adapter_dir``. Returns ``None`` when there is none or the directory does not exist. ``loader``
    replaces the Hugging Face loader (tests).
    """
    cfg: dict[str, Any] = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    decision = cfg.get("decision") or {}
    chosen = adapter_dir or os.environ.get(ADAPTER_ENV) or decision.get("adapter_dir")
    if not chosen or not Path(chosen).is_dir():
        return None
    probs = (loader or hf_probs_fn)(cfg["base_model"], Path(chosen), int(cfg["max_length"]))
    return ClassifierSignal(TriageClassifier(probs, DecisionRule.from_config(decision)), timeout_s)
