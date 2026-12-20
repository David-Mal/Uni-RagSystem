"""Stage 4 of the orchestrator: verification with one retry, and the final text (plan §5.8).

The value store holds the values of this run's tool outputs, the chunk store the metadata of the approved synthesis
chunks. The renderer here is the interim one of the orchestrator: fixed texts from ``src/gate/messages.py``, the claims'
fixed texts and tool values, nothing generated. M10 (#117) replaces it with the full renderer.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.gate import messages
from src.orchestrator.labels import Abstention
from src.schemas import EvidenceLevel
from src.tools.common import Value
from src.verifier.verify import ABSTENTION, ChunkInfo, VerificationResult, fallback_template, parse_claim, verify

ABSTAIN_FULL = "There is not enough data for an analysis:"
PARTIAL = "Not assessed:"
NOTHING_FOUND = "No hypothesis from the analysis applies to this log."
EXCLUDED = "Left out of this analysis: {names}."
INSUFFICIENT_TEXT = "The log does not provide enough evidence to assess this hypothesis."


def value_store(results: Sequence[Mapping[str, Any]]) -> dict[str, Value]:
    """Every value of this run's tool outputs, by id."""
    store: dict[str, Value] = {}
    for result in results:
        for raw in result.get("values", []) if isinstance(result, Mapping) else []:
            value = Value.model_validate(raw)
            store[value.value_id] = value
    return store


def chunk_store() -> dict[str, ChunkInfo]:
    """Metadata of the approved synthesis chunks (none until the citation check approves documents)."""
    from src.rag.corpus import load_synthesis_chunks

    return {c.chunk_id: ChunkInfo.model_validate(c.metadata) for c in load_synthesis_chunks()}


@dataclass(frozen=True)
class Verified:
    """Outcome of stage 4: ``mode`` is ``verified``, ``fallback`` (template text from passing claims) or ``none``."""

    mode: str
    claims: list[dict[str, Any]]
    result: VerificationResult | None
    text: str | None = None


Retry = Callable[[list[dict[str, Any]], VerificationResult], list[dict[str, Any]]]


def drop_failing(claims: list[dict[str, Any]], result: VerificationResult) -> list[dict[str, Any]]:
    """Retry of a deterministic controller: it cannot rephrase, so it keeps the claims that passed."""
    return [c for c, check in zip(claims, result.per_claim, strict=True) if check.ok]


def verify_with_retry(
    claims: list[dict[str, Any]],
    check: Callable[[list[dict[str, Any]]], VerificationResult],
    retry: Retry,
    values: Mapping[str, Value],
) -> Verified:
    """Verify, retry once with the errors, then fall back to the template answer, then nothing (plan §5.8)."""
    if not claims:
        return Verified("verified", [], None)
    first = check(claims)
    if first.ok:
        return Verified("verified", claims, first)
    second_claims = retry(claims, first)
    second = check(second_claims) if second_claims else first
    if second_claims and second.ok:
        return Verified("verified", second_claims, second)
    pool, result = (second_claims, second) if second_claims else (claims, first)
    passing = [c for c, chk in zip(pool, result.per_claim, strict=True) if chk.ok]
    if passing:
        return Verified("fallback", passing, result, fallback_template(pool, result, values))
    return Verified("none", [], result)


def verify_claims(
    claims: list[dict[str, Any]],
    results: Sequence[Mapping[str, Any]],
    allowed_exercise_ids: frozenset[str],
    allowed_hypotheses: frozenset[str],
    retry: Retry = drop_failing,
    chunks: Mapping[str, ChunkInfo] | None = None,
) -> Verified:
    values = value_store(results)
    chunks = chunk_store() if chunks is None else chunks

    def check(batch: list[dict[str, Any]]) -> VerificationResult:
        return verify(batch, values, chunks, allowed_exercise_ids, allowed_hypotheses)

    return verify_with_retry(claims, check, retry, values)


def _number(value: Value) -> str:
    if isinstance(value.value, float):
        text = f"{value.value:.2f}".rstrip("0").rstrip(".")
        return "0" if text == "-0" else text
    return str(value.value)


def render_claims(claims: Sequence[Mapping[str, Any]], values: Mapping[str, Value]) -> list[str]:
    lines = []
    for raw in claims:
        claim = parse_claim(raw)
        if isinstance(claim, list):
            continue
        subject = f" [{claim.exercise_id}]" if claim.exercise_id else ""
        # A generated explanation can assert a conclusion even when its own evidence level rules one out.
        text = INSUFFICIENT_TEXT if claim.evidence_level is EvidenceLevel.INSUFFICIENT else claim.text
        lines.append(f"- {claim.hypothesis_label.value}{subject}, {claim.evidence_level.value}: {text}")
        for i in claim.numbers:
            v = values[i]
            lines.append(f"  - {v.name.replace('_', ' ')}: {_number(v)}{f' {v.unit}' if v.unit else ''}")
        if claim.citations:
            lines.append(f"  - Sources: {', '.join(claim.citations)}")
    return lines


def render(
    *,
    abstention: Abstention,
    verified: Verified | None,
    values: Mapping[str, Value],
    disclaimer_flags: Sequence[str],
    excluded_names: Sequence[str],
) -> str:
    """Text of an analysis that the gate allowed (green or yellow): claims or abstention, then the fixed texts."""
    parts: list[str] = []
    if abstention.abstain == "full":
        parts.append("\n".join([ABSTAIN_FULL, *(f"- {r}" for r in abstention.reasons)]))
    elif verified is not None and verified.mode == "fallback" and verified.text:
        parts.append(verified.text)
    elif verified is not None and verified.claims:
        parts.append("\n".join(render_claims(verified.claims, values)))
    elif verified is not None and verified.mode == "none":
        parts.append(ABSTENTION)
    else:
        parts.append(NOTHING_FOUND)
    if abstention.abstain == "partial":
        parts.append("\n".join([PARTIAL, *(f"- {r}" for r in abstention.reasons)]))
    for flag in disclaimer_flags:
        parts.append(messages.FLAG_TEXTS[flag])
    if excluded_names:
        parts.append(EXCLUDED.format(names=", ".join(sorted(excluded_names))))
    return "\n\n".join(parts)
