"""Local conversation memory: the last N spoken exchanges, stored on this Mac only.

What is stored: the user's transcribed command and FRIDAY's spoken reply, each capped in length.
What is NOT stored: screenshots, OCR text, element dumps, file contents, or raw planner JSON.
The file is written atomically with owner-only permissions. A corrupt file is set aside, not
loaded, and the memory starts empty. The user can clear it at any time.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

MAX_TEXT = 500
ROLES = ("user", "friday")


@dataclass(frozen=True)
class Turn:
    at: float
    role: str
    text: str


class ConversationMemory:
    def __init__(self, path: Path, max_turns: int = 50, clock: Callable[[], float] = time.time) -> None:
        if max_turns < 1:
            raise ValueError("max_turns must be at least 1")
        self._path = Path(path)
        self._max = max_turns
        self._clock = clock
        self.load_error: str | None = None
        self._turns: list[Turn] = self._load()

    # ----- storage -----

    def _load(self) -> list[Turn]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                raise ValueError("not a list")
            turns = []
            for item in raw[-self._max:]:
                if not isinstance(item, dict) or item.get("role") not in ROLES:
                    raise ValueError("bad turn")
                turns.append(Turn(float(item["at"]), item["role"], str(item["text"])[:MAX_TEXT]))
            return turns
        except (OSError, ValueError, KeyError, TypeError):
            # Set the broken file aside so nothing is silently overwritten, then start empty.
            broken = self._path.with_suffix(self._path.suffix + ".corrupt")
            try:
                os.replace(self._path, broken)
            except OSError:
                pass
            self.load_error = "memory file was unreadable and was set aside; starting empty"
            return []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps([asdict(t) for t in self._turns], ensure_ascii=False, indent=1)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".memory-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self._path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ----- API -----

    def add(self, role: str, text: str) -> None:
        if role not in ROLES:
            raise ValueError("role must be 'user' or 'friday'")
        cleaned = " ".join(str(text).split())[:MAX_TEXT]
        if not cleaned:
            return
        self._turns = (self._turns + [Turn(self._clock(), role, cleaned)])[-self._max:]
        self._save()

    def recent(self, n: int = 10) -> list[Turn]:
        return list(self._turns[-n:]) if n > 0 else []

    def as_context(self, n: int = 10) -> str:
        """Plain text for the planner prompt. Not JSON, not logs."""
        return "\n".join(f"{'User' if t.role == 'user' else 'FRIDAY'}: {t.text}" for t in self.recent(n))

    def clear(self) -> None:
        self._turns = []
        if self._path.exists():
            self._path.unlink()

    def __len__(self) -> int:
        return len(self._turns)
