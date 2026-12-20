"""Helpers of the orchestrator tests: small OpenGym exports written on the fly, and fake model signals."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

from src.gate.signals import SignalReading
from src.schemas import TriageLevel

HEADER = (
    "date,start_time,end_time,workout,workout_note,exercise,exercise_id,body_part,superset_id,set,set_type,side,"
    "weight,unit,reps,rpe,rir,distance_km,seconds,incline,resistance_level,note,set_note,tempo,bands,set_color"
)
BENCH, SQUAT = "Barbell Bench Press", "Barbell Squat"
BENCH_ID, SQUAT_ID = "Barbell_Bench_Press_-_Medium_Grip", "Barbell_Squat"
LAST = date(2026, 11, 30)
Row = tuple[int, str, float, int, str]  # days before LAST, exercise, weight, reps, set note


def opengym_csv(path: Path, rows: Sequence[Row]) -> Path:
    lines = [HEADER]
    for n, (before, exercise, weight, reps, note) in enumerate(rows, start=1):
        d = LAST - timedelta(days=before)
        lines.append(
            f"{d},{d} 18:00,{d} 19:00,W,,{exercise},,,,{n},normal,,{weight:g},kg,{reps},,,,,,,,{note},,,"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def sessions(exercise: str, days: Sequence[int], note_on: int | None = None, note: str = "") -> list[Row]:
    """Three sets of 100 x 5 per session; ``note`` goes on the first set of the session ``note_on`` days before."""
    return [(d, exercise, 100.0, 5, note if (d == note_on and i == 0) else "") for d in days for i in range(3)]


EVERY_3_TO_4 = [0, 4, 7, 11, 14, 18, 21, 25, 28, 32, 35, 38]  # 12 sessions over 39 days, gaps of 3-4 days


class Linker:
    """A fake extractor: green, linked to the exercise whose name the text contains (the rules give the level)."""

    def assess(self, text: str) -> SignalReading:
        lowered = text.lower()
        linked = BENCH_ID if "bench" in lowered else SQUAT_ID if "squat" in lowered else None
        return SignalReading(TriageLevel.GREEN, linked)


class Green:
    def assess(self, text: str) -> TriageLevel:
        return TriageLevel.GREEN
