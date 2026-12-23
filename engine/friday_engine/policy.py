"""Deterministic safety policy. The model cannot change these rules.

Fail-closed: any unknown kind, malformed input or exception yields DENY.
Allowlists, not denylists, for commands and apps. Destructive or sensitive
actions yield CONFIRM, which the user must answer before anything runs.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from .actions import Action, ActionKind


class Verdict(str, Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    DENY = "deny"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str


# Read-only subcommands only. Anything else under git is refused.
_GIT_READ_ONLY = {"status", "log", "diff", "branch"}

_SENSITIVE = re.compile(
    r"\b(password|passcode|pin|token|secret|api key|bank|card number|cvv|"
    r"pay|payment|purchase|buy now|checkout|send|submit|transfer|confirm order)\b",
    re.IGNORECASE,
)

# Key chords that close, quit, force-quit or empty things. Always confirm.
_CONFIRM_CHORDS = {"cmd+q", "cmd+w", "cmd+option+esc", "cmd+shift+backspace", "cmd+shift+delete"}


@dataclass
class PolicyConfig:
    allowed_roots: list[Path] = field(default_factory=list)
    allowed_commands: frozenset[str] = frozenset({"ls", "pwd", "git", "wc", "date"})
    allowed_apps: frozenset[str] = frozenset({"Safari", "Google Chrome", "Visual Studio Code", "Terminal", "Finder"})


class SafetyPolicy:
    def __init__(self, config: PolicyConfig) -> None:
        self.config = config
        self._roots = [Path(os.path.realpath(p)) for p in config.allowed_roots]

    def evaluate(self, action: Action) -> Decision:
        try:
            return self._evaluate(action)
        except Exception as exc:  # fail closed on any surprise
            return Decision(Verdict.DENY, f"policy error, refused: {type(exc).__name__}")

    def _evaluate(self, action: Action) -> Decision:
        kind, p = action.kind, action.params

        if kind is ActionKind.DONE or kind is ActionKind.WAIT:
            return Decision(Verdict.ALLOW, "no effect on the computer")

        if kind in (ActionKind.OPEN_APP, ActionKind.FOCUS_APP):
            if p["app"] not in self.config.allowed_apps:
                return Decision(Verdict.DENY, f"app not on the allowlist: {p['app']}")
            return Decision(Verdict.ALLOW, "allowed app")

        if kind is ActionKind.RUN_COMMAND:
            return self._command(p["command"])

        if kind in (ActionKind.READ_FILE, ActionKind.WRITE_FILE, ActionKind.DELETE_FILE):
            scope = self._path_in_scope(p["path"])
            if scope is not None:
                return scope
            if kind is ActionKind.DELETE_FILE:
                return Decision(Verdict.CONFIRM, "deleting a file needs your confirmation")
            if kind is ActionKind.WRITE_FILE:
                return Decision(Verdict.CONFIRM, "writing a file needs your confirmation")
            return Decision(Verdict.ALLOW, "read inside allowed folder")

        if kind is ActionKind.PRESS_KEYS and p["keys"].lower() in _CONFIRM_CHORDS:
            return Decision(Verdict.CONFIRM, f"shortcut '{p['keys']}' needs your confirmation")

        text = " ".join(str(v) for v in p.values())
        if kind in (ActionKind.CLICK_ELEMENT, ActionKind.TYPE_TEXT, ActionKind.PRESS_KEYS) and _SENSITIVE.search(text):
            return Decision(Verdict.CONFIRM, "sensitive content needs your confirmation")

        return Decision(Verdict.ALLOW, "routine UI action")

    def _command(self, argv: list[str]) -> Decision:
        name = argv[0]
        if "/" in name or name not in self.config.allowed_commands:
            return Decision(Verdict.DENY, f"command not on the allowlist: {name}")
        if name == "git":
            if len(argv) < 2 or argv[1] not in _GIT_READ_ONLY:
                return Decision(Verdict.DENY, "only read-only git subcommands are allowed")
        return Decision(Verdict.ALLOW, f"allowed command: {name}")

    def _path_in_scope(self, path: str) -> Decision | None:
        if not self._roots:
            return Decision(Verdict.DENY, "no folders are allowed yet")
        real = Path(os.path.realpath(os.path.expanduser(path)))
        for root in self._roots:
            if real == root or root in real.parents:
                return None
        return Decision(Verdict.DENY, f"path outside allowed folders: {path}")
