"""FRIDAY engine: typed actions, fail-closed policy, control words, verified task loop.

Pure Python, no macOS APIs. The macOS app supplies real implementations of the
Observer, Executor and Verifier protocols; this package decides what is allowed
and whether a result is actually verified.
"""

from .actions import Action, ActionKind, ActionError, parse_action
from .policy import Decision, Verdict, SafetyPolicy, PolicyConfig
from .control import Control, parse_control
from .task import TaskRunner, TaskResult, TaskStatus, Observation, Observer, Planner, Executor, Verifier, Confirmer

__all__ = [
    "Action", "ActionKind", "ActionError", "parse_action",
    "Decision", "Verdict", "SafetyPolicy", "PolicyConfig",
    "Control", "parse_control",
    "TaskRunner", "TaskResult", "TaskStatus", "Observation",
    "Observer", "Planner", "Executor", "Verifier", "Confirmer",
]
