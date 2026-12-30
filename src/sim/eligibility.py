"""Isolate the unresolved population in indicator-spec sections 6 and 8.

Development assumption authorized by Filip on 2026-12-08; NOT a David-approved
specification decision. No per-exercise session/RPE minimum is imposed here.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from .schema import nonempty


@dataclass(frozen=True)
class EligibilityPolicy:
    name: str = "matched-working-window"
    status: str = "provisional"
    decision_ref: str | None = None

    def __post_init__(self) -> None:
        if self.name != "matched-working-window" or self.status not in ("provisional", "confirmed"):
            raise ValueError("unsupported eligibility policy or status")
        if self.status == "confirmed":
            nonempty(self.decision_ref, "David's public eligibility decision reference")

    def require_final_decision(self) -> None:
        if self.status != "confirmed":
            raise ValueError("final golden certification blocked: David has not confirmed eligible_exercise_ids")


def eligible_exercises(rows: Iterable[object], as_of: date, window_days: int) -> tuple[str, ...]:
    """Rows are already matched, working and gate-allowed by the caller."""
    return tuple(sorted({r.exercise_id for r in rows if 0 <= (as_of - r.at.date()).days < window_days}))
