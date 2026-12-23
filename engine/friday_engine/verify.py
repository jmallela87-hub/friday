"""Deterministic postcondition checks. The planner states what should be visible; this checks it literally.

Supported keys (at least one required; any other key fails closed):
  text_contains: substring that must appear in the fresh observation
  text_absent:   substring that must not appear in the fresh observation
"""

from __future__ import annotations

from typing import Any

from .task import Observation

_KEYS = frozenset({"text_contains", "text_absent"})


class TextVerifier:
    def check(self, expect: dict[str, Any], after: Observation) -> bool:
        if not isinstance(expect, dict) or not expect or not set(expect) <= _KEYS:
            return False
        contains = expect.get("text_contains")
        absent = expect.get("text_absent")
        if contains is not None and (not isinstance(contains, str) or not contains):
            return False
        if absent is not None and (not isinstance(absent, str) or not absent):
            return False
        if contains is not None and contains not in after.text:
            return False
        if absent is not None and absent in after.text:
            return False
        return True
