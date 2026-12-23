"""The FRIDAY state machine. Every state the UI shows comes from one of these transitions.

Illegal transitions raise InvalidTransition. Nothing is silently ignored, so a missing event
shows up in tests and logs instead of as a wrong orb animation.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class State(str, Enum):
    IDLE = "idle"
    SLEEPING = "sleeping"
    LISTENING = "listening"
    WAKE_DETECTED = "wake_detected"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    PLANNING = "planning"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    WORKING = "working"
    OBSERVING = "observing"
    SPEAKING = "speaking"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"
    DISABLED = "disabled"


class Event(str, Enum):
    ENABLE = "enable"
    DISABLE = "disable"
    SLEEP = "sleep"
    WAKE_WORD = "wake_word"
    LISTENING_STARTED = "listening_started"
    SPEECH_ENDED = "speech_ended"
    TRANSCRIPT_OK = "transcript_ok"
    TRANSCRIPT_FAILED = "transcript_failed"
    PLAN_REQUESTED = "plan_requested"
    PLAN_READY = "plan_ready"
    CONFIRMATION_NEEDED = "confirmation_needed"
    CONFIRMED = "confirmed"
    DENIED = "denied"
    ACTION_SENT = "action_sent"
    OBSERVED = "observed"
    VERIFIED_CONTINUE = "verified_continue"
    TASK_COMPLETE = "task_complete"
    RECOVER = "recover"
    PAUSE = "pause"
    RESUME = "resume"
    CANCEL = "cancel"
    SPEAK_STARTED = "speak_started"
    SPEAK_FINISHED = "speak_finished"
    FAIL = "fail"
    RESET = "reset"


class InvalidTransition(RuntimeError):
    def __init__(self, state: State, event: Event) -> None:
        super().__init__(f"event {event.value} is not allowed in state {state.value}")
        self.state = state
        self.event = event


# States in which a task or capture is in progress. Cancel and Pause apply here.
ACTIVE = {State.LISTENING, State.WAKE_DETECTED, State.TRANSCRIBING, State.THINKING, State.PLANNING,
          State.AWAITING_CONFIRMATION, State.WORKING, State.OBSERVING, State.SPEAKING}
PAUSABLE = {State.THINKING, State.PLANNING, State.WORKING, State.OBSERVING}

_TABLE: dict[tuple[State, Event], State] = {
    (State.IDLE, Event.WAKE_WORD): State.WAKE_DETECTED,
    (State.SLEEPING, Event.WAKE_WORD): State.WAKE_DETECTED,
    (State.WAKE_DETECTED, Event.LISTENING_STARTED): State.LISTENING,
    (State.LISTENING, Event.SPEECH_ENDED): State.TRANSCRIBING,
    (State.TRANSCRIBING, Event.TRANSCRIPT_OK): State.THINKING,
    (State.TRANSCRIBING, Event.TRANSCRIPT_FAILED): State.ERROR,
    (State.THINKING, Event.PLAN_REQUESTED): State.PLANNING,
    (State.PLANNING, Event.PLAN_READY): State.WORKING,
    (State.WORKING, Event.CONFIRMATION_NEEDED): State.AWAITING_CONFIRMATION,
    (State.AWAITING_CONFIRMATION, Event.CONFIRMED): State.WORKING,
    (State.AWAITING_CONFIRMATION, Event.DENIED): State.CANCELLED,
    (State.WORKING, Event.ACTION_SENT): State.OBSERVING,
    (State.OBSERVING, Event.OBSERVED): State.OBSERVING,
    (State.OBSERVING, Event.VERIFIED_CONTINUE): State.PLANNING,
    (State.OBSERVING, Event.TASK_COMPLETE): State.SPEAKING,
    (State.OBSERVING, Event.RECOVER): State.PLANNING,
    (State.SPEAKING, Event.SPEAK_FINISHED): State.COMPLETED,
    (State.COMPLETED, Event.RESET): State.IDLE,
    (State.CANCELLED, Event.RESET): State.IDLE,
    (State.ERROR, Event.RESET): State.IDLE,
    (State.PAUSED, Event.RESUME): State.WORKING,  # overridden below to return to the paused state
    (State.IDLE, Event.SLEEP): State.SLEEPING,
    (State.COMPLETED, Event.SLEEP): State.SLEEPING,
    (State.CANCELLED, Event.SLEEP): State.SLEEPING,
    (State.ERROR, Event.SLEEP): State.SLEEPING,
    (State.DISABLED, Event.ENABLE): State.IDLE,
    (State.ERROR, Event.SPEAK_STARTED): State.SPEAKING,
    (State.CANCELLED, Event.SPEAK_STARTED): State.SPEAKING,
    (State.COMPLETED, Event.SPEAK_STARTED): State.SPEAKING,
}
# Cancel also applies while paused, so a paused task can always be stopped.
for _s in ACTIVE | {State.PAUSED}:
    _TABLE[(_s, Event.FAIL)] = State.ERROR
    _TABLE[(_s, Event.CANCEL)] = State.CANCELLED
for _s in PAUSABLE:
    _TABLE[(_s, Event.PAUSE)] = State.PAUSED
for _s in set(State) - {State.DISABLED}:
    _TABLE[(_s, Event.DISABLE)] = State.DISABLED
# Sleep is allowed only when no task is running. Mid-task sleep is refused; cancel first.
for _s in (State.LISTENING, State.WAKE_DETECTED):
    _TABLE[(_s, Event.SLEEP)] = State.SLEEPING


@dataclass
class Transition:
    at: float
    before: State
    event: Event
    after: State


@dataclass
class VoiceStateMachine:
    clock: Callable[[], float] = time.monotonic
    on_change: Callable[[State, State, Event], None] | None = None
    state: State = State.IDLE
    history: list[Transition] = field(default_factory=list)
    _resume_to: State | None = None
    _speak_then: State | None = None

    def can(self, event: Event) -> bool:
        return self._target(event) is not None

    def apply(self, event: Event) -> State:
        target = self._target(event)
        if target is None:
            raise InvalidTransition(self.state, event)
        before = self.state
        if event is Event.PAUSE:
            self._resume_to = before
        elif event is Event.RESUME:
            target = self._resume_to or State.WORKING
            self._resume_to = None
        elif event is Event.TASK_COMPLETE:
            self._speak_then = State.COMPLETED
        elif event is Event.SPEAK_FINISHED and self._speak_then is not None:
            target = self._speak_then
            self._speak_then = None
        self.state = target
        self.history.append(Transition(self.clock(), before, event, target))
        if self.on_change and before is not target:
            self.on_change(before, target, event)
        return target

    def _target(self, event: Event) -> State | None:
        if event is Event.RESUME and self.state is State.PAUSED:
            return self._resume_to or State.WORKING
        if event is Event.SPEAK_FINISHED and self.state is State.SPEAKING:
            return self._speak_then or State.IDLE
        return _TABLE.get((self.state, event))


def is_listening_state(state: State) -> bool:
    """The microphone stream may run only in these states."""
    return state in {State.LISTENING, State.WAKE_DETECTED}


def wake_word_active(state: State) -> bool:
    """Wake-word detection runs only when FRIDAY is awake and not in the middle of a task."""
    return state in {State.IDLE, State.SLEEPING, State.COMPLETED, State.CANCELLED, State.ERROR}
