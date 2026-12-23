"""Verified task loop: Observe → Plan → Validate → Confirm → Execute → Observe → Verify → Recover.

The loop never reports success unless the planner's stated postcondition is
checked against a fresh observation. Real Observer, Planner, Executor, Verifier
and Confirmer implementations are supplied by the macOS app; tests supply fakes.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Protocol

from .actions import Action, ActionError, ActionKind, parse_action
from .control import Control
from .policy import SafetyPolicy, Verdict


class TaskStatus(str, Enum):
    DONE = "done"            # postcondition verified
    CANCELLED = "cancelled"  # user said cancel
    STOPPED = "stopped"      # step or time budget reached
    BLOCKED = "blocked"      # refused by policy or by the user, too many times
    FAILED = "failed"        # repeated failures, planner error or unverified result


@dataclass(frozen=True)
class Observation:
    text: str          # accessibility or OCR summary of the visible screen
    fingerprint: str   # stable hash of that summary, used to detect change
    image_png: bytes | None = None    # validated PNG screenshot, present only when requested and fresh
    captured_at: float | None = None  # unix time the screenshot was taken


@dataclass
class TaskResult:
    status: TaskStatus
    reason: str
    summary: str = ""
    steps: int = 0
    history: list[str] = field(default_factory=list)
    code: str = ""  # stable machine-readable reason, e.g. "no_accessibility", "model_error"


class Observer(Protocol):
    def observe(self) -> Observation: ...


class Planner(Protocol):
    def next_step(self, goal: str, observation: Observation, history: list[str]) -> dict[str, Any]:
        """Return {"action": {...}, "expect": {...}} as JSON-compatible data."""


class Executor(Protocol):
    def execute(self, action: Action) -> None: ...


class Verifier(Protocol):
    def check(self, expect: dict[str, Any], after: Observation) -> bool: ...


class Confirmer(Protocol):
    def confirm(self, action: Action, reason: str) -> bool: ...


class TaskRunner:
    def __init__(
        self,
        *,
        policy: SafetyPolicy,
        observer: Observer,
        planner: Planner,
        executor: Executor,
        verifier: Verifier,
        confirmer: Confirmer,
        max_steps: int = 30,
        max_seconds: float = 300.0,
        max_failures: int = 3,
        clock: Callable[[], float] = time.monotonic,
        poll_seconds: float = 0.05,
        killswitch: Any = None,
    ) -> None:
        self._policy = policy
        self._observer = observer
        self._planner = planner
        self._executor = executor
        self._verifier = verifier
        self._confirmer = confirmer
        self._max_steps = max_steps
        self._max_seconds = max_seconds
        self._max_failures = max_failures
        self._clock = clock
        self._poll = poll_seconds
        self._resume = threading.Event()
        self._resume.set()
        self._cancelled = threading.Event()
        self._killswitch = killswitch  # optional: any object with a `.stopped` bool and `.reason`

    # Called from the voice engine on another thread.
    def control(self, word: Control) -> None:
        if word is Control.PAUSE:
            self._resume.clear()
        elif word is Control.RESUME:
            self._resume.set()
        elif word is Control.CANCEL:
            self._cancelled.set()
            self._resume.set()  # wake a paused loop so it can exit

    def _hard_stopped(self) -> bool:
        return bool(self._killswitch is not None and self._killswitch.stopped)

    def _stop_reason(self) -> str:
        if self._hard_stopped() and getattr(self._killswitch, "reason", None):
            return f"stopped: {self._killswitch.reason}"
        return "cancelled by you"

    def run(self, goal: str) -> TaskResult:
        history: list[str] = []
        failures = 0
        steps = 0
        last_error_code = "execute_failed"
        started = self._clock()

        while True:
            if self._cancelled.is_set() or self._hard_stopped():
                return TaskResult(TaskStatus.CANCELLED, self._stop_reason(), steps=steps, history=history, code="cancelled")
            while not self._resume.wait(self._poll):
                if self._cancelled.is_set() or self._hard_stopped():
                    return TaskResult(TaskStatus.CANCELLED, self._stop_reason(), steps=steps, history=history, code="cancelled")
            if steps >= self._max_steps or self._clock() - started > self._max_seconds:
                return TaskResult(TaskStatus.STOPPED, "step or time budget reached", steps=steps, history=history, code="budget_reached")

            try:
                before = self._observer.observe()
            except Exception as exc:
                return TaskResult(TaskStatus.FAILED, f"could not observe the screen: {type(exc).__name__}",
                                  steps=steps, history=history, code=getattr(exc, "code", "observe_failed"))

            if self._hard_stopped():  # Esc pressed while observing: plan nothing further
                return TaskResult(TaskStatus.CANCELLED, self._stop_reason(), steps=steps, history=history, code="cancelled")

            try:
                raw = self._planner.next_step(goal, before, history)
                action = parse_action(raw.get("action"))
            except ActionError as exc:
                failures += 1
                history.append(f"rejected plan: {exc}")
                if failures >= self._max_failures:
                    return TaskResult(TaskStatus.FAILED, f"planner kept producing invalid actions: {exc}",
                                      steps=steps, history=history, code="invalid_plan")
                continue
            except Exception as exc:  # planner unavailable: fail closed
                if self._cancelled.is_set() or self._hard_stopped() or type(exc).__name__ == "Cancelled":
                    return TaskResult(TaskStatus.CANCELLED, self._stop_reason(), steps=steps, history=history, code="cancelled")
                return TaskResult(TaskStatus.FAILED, f"planner error: {type(exc).__name__}",
                                  steps=steps, history=history, code=getattr(exc, "code", "planner_failed"))

            if action.kind is ActionKind.DONE:
                expect = raw.get("expect")
                if isinstance(expect, dict) and self._verifier.check(expect, before):
                    return TaskResult(TaskStatus.DONE, "postcondition verified", action.params["summary"],
                                      steps=steps, history=history, code="verified")
                failures += 1
                history.append("claimed done, but the result could not be verified")
                if failures >= self._max_failures:
                    return TaskResult(TaskStatus.FAILED, "result never verified", steps=steps, history=history, code="unverified")
                continue

            decision = self._policy.evaluate(action)
            if decision.verdict is Verdict.DENY:
                failures += 1
                history.append(f"refused by policy: {decision.reason}")
                if failures >= self._max_failures:
                    return TaskResult(TaskStatus.BLOCKED, decision.reason, steps=steps, history=history, code="policy_refused")
                continue
            if decision.verdict is Verdict.CONFIRM and not self._confirmer.confirm(action, decision.reason):
                failures += 1
                history.append(f"you declined: {decision.reason}")
                if failures >= self._max_failures:
                    return TaskResult(TaskStatus.BLOCKED, "declined by you", steps=steps, history=history, code="user_declined")
                continue

            if self._hard_stopped():  # Esc pressed during planning or a confirmation: execute nothing
                return TaskResult(TaskStatus.CANCELLED, self._stop_reason(), steps=steps, history=history, code="cancelled")

            try:
                self._executor.execute(action)
            except Exception as exc:
                failures += 1
                last_error_code = getattr(exc, "code", "execute_failed")
                history.append(f"{action.kind.value} failed: {type(exc).__name__}")
                if failures >= self._max_failures:
                    return TaskResult(TaskStatus.FAILED, "repeated execution failures", steps=steps, history=history, code=last_error_code)
                continue

            steps += 1
            expect = raw.get("expect")
            try:
                after = self._observer.observe()
                verified = isinstance(expect, dict) and self._verifier.check(expect, after)
            except Exception:
                verified = False

            if verified:
                failures = 0
                history.append(f"verified: {action.kind.value}")
            else:
                failures += 1
                history.append(f"not verified after {action.kind.value}; replanning")
                if failures >= self._max_failures:
                    return TaskResult(TaskStatus.FAILED, "actions did not produce the expected result",
                                      steps=steps, history=history, code="unverified")
