"""Fixtures of the orchestrator tests."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from src.gate.signals import GateSignals
from tests.orchestrator.helpers import Green, Linker, Row, opengym_csv


@pytest.fixture
def write(tmp_path: Path) -> Callable[..., Path]:
    counter = iter(range(1000))

    def make(rows: Sequence[Row]) -> Path:
        return opengym_csv(tmp_path / f"log{next(counter)}.csv", rows)

    return make


@pytest.fixture
def signals() -> GateSignals:
    return GateSignals(extractor=Linker(), classifier=Green())
