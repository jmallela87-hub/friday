"""Test doubles for the desktop backend. Used by tests only; not a real backend."""

from __future__ import annotations

from typing import Any

from friday_engine.actions import Action
from friday_engine.task import Observation


class FakeObserver:
    def __init__(self, screens):
        self._screens = list(screens)
        self._last = self._screens[0] if self._screens else ""

    def observe(self) -> Observation:
        if self._screens:
            self._last = self._screens.pop(0)
        return Observation(text=self._last, fingerprint=self._last)


class ScriptedPlanner:
    def __init__(self, steps):
        self._steps = list(steps)

    def next_step(self, goal: str, observation: Observation, history: list[str]) -> dict[str, Any]:
        if not self._steps:
            raise RuntimeError("planner out of steps")
        return self._steps.pop(0)


class FakeExecutor:
    def __init__(self, fail: bool = False) -> None:
        self.ran: list[Action] = []
        self._fail = fail

    def execute(self, action: Action) -> None:
        if self._fail:
            raise OSError("fake failure")
        self.ran.append(action)


class FakeVerifier:
    def check(self, expect: dict[str, Any], after: Observation) -> bool:
        return expect.get("text_visible") in after.text
