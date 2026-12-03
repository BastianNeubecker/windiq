"""Worker liveness file and the ``--check`` healthcheck (no database needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

from windiq.worker import (
    LIVENESS_CYCLE_BUDGET_SECONDS,
    CycleReport,
    Liveness,
    Worker,
    main,
)

OK = CycleReport(run_id=1, ingest_status="ok", calculation_status="unchanged", calculation_id=1)


class Clock:
    def __init__(self, now: float = 1_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_check_fails_without_file(tmp_path: Path) -> None:
    assert not Liveness(tmp_path / "alive").check()


def test_check_holds_until_the_deadline(tmp_path: Path) -> None:
    clock = Clock()
    live = Liveness(tmp_path / "alive", clock=clock)
    live.beat(30)
    assert live.check()
    clock.now += 30
    assert live.check()
    clock.now += 0.01
    assert not live.check()


def test_check_rejects_garbage(tmp_path: Path) -> None:
    path = tmp_path / "alive"
    path.write_text("not-a-number")
    assert not Liveness(path).check()


def test_beat_does_not_raise_when_unwritable(tmp_path: Path) -> None:
    Liveness(tmp_path / "missing-dir" / "alive").beat(10)  # logged, not raised


def test_loop_beats_and_clears_on_exit(tmp_path: Path) -> None:
    path = tmp_path / "alive"
    seen: list[bool] = []
    live = Liveness(path)

    def cycle() -> CycleReport:
        seen.append(live.check())
        return OK

    worker = Worker(cycle, interval_seconds=0.0, liveness=live)
    worker.run(max_cycles=2)
    assert seen == [True, True]  # deadline written before each cycle
    assert not path.exists()  # a stopped worker is not alive


def test_cycle_deadline_covers_the_cycle_budget(tmp_path: Path) -> None:
    clock = Clock()
    live = Liveness(tmp_path / "alive", clock=clock)
    deadlines: list[float] = []

    def cycle() -> CycleReport:
        deadlines.append(float(live.path.read_text()))
        return OK

    Worker(cycle, interval_seconds=0.0, liveness=live).run(max_cycles=1)
    assert deadlines == [pytest.approx(clock.now + LIVENESS_CYCLE_BUDGET_SECONDS)]


def test_main_check_exit_codes(tmp_path: Path) -> None:
    path = tmp_path / "alive"
    assert main(["--check", "--liveness-file", str(path)]) == 1
    Liveness(path).beat(60)
    assert main(["--check", "--liveness-file", str(path)]) == 0
    Liveness(path).beat(-1)
    assert main(["--check", "--liveness-file", str(path)]) == 1
