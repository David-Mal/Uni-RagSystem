"""Inputs and outputs shared by the gated controllers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from typing import Any

from src.gate.gate import AgentContext
from src.orchestrator.labels import HypothesisAssertion


@dataclass(frozen=True)
class LocalFacts:
    """Local observations and the gate decision for this request."""

    ingest_flags: tuple[str, ...] = ()
    notes: tuple[tuple[date, str], ...] = ()
    as_of: date | None = None
    focus_exercise: str | None = None
    exercise_names: Mapping[str, str] = field(default_factory=dict)
    context: AgentContext | None = None
    for_exercises: Callable[[tuple[str, ...]], LocalFacts] | None = None


@dataclass(frozen=True)
class ActionTrace:
    """One model step and its dispatch outcome, without raw prompts or arguments."""

    step: int
    action: str | None
    dispatched: bool
    elapsed_seconds: float
    code: str | None = None
    value_ids: tuple[str, ...] = ()
    chunk_ids: tuple[str, ...] = ()


@dataclass
class AgentOutput:
    """Evidence for verification and the controller's execution outcome."""

    sufficiency: dict[str, Any]
    assertions: list[HypothesisAssertion]
    claims: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    stop_reason: str | None = None
    reasons: tuple[str, ...] = ()
    trace: tuple[ActionTrace, ...] = ()
    plan: str | None = None
    used_fallback: bool = False


@lru_cache(maxsize=1)
def controller_model() -> tuple[Any, Any]:
    """Load the base model only for a gated model request. Keep its native weight precision on CPU."""
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
    except ImportError as exc:
        raise RuntimeError("Model controllers require the ml group. Run `uv sync --locked --group ml`.") from exc

    name = "Qwen/Qwen3-1.7B"
    tokenizer = AutoTokenizer.from_pretrained(name)
    # On a CPU-only host automatic device placement can offload layers to disk for every token.
    placement = "auto" if torch.cuda.is_available() else None
    model = AutoModelForCausalLM.from_pretrained(name, device_map=placement, dtype="auto")
    return tokenizer, model.eval()
