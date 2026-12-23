"""Planner that asks a local Ollama model for the next FRIDAY action.

New code, not ported: Open Skydive's Ollama provider depends on httpx and its own line-command
prompt; FRIDAY uses typed JSON actions and a stdlib-only engine. Transport lives in
friday_engine/llm/ollama.py.

Fail-closed rules:
- Loopback endpoints only.
- The reply must be a JSON object with an "action" object, else PlannerError.
- The action itself is validated later by parse_action in the task runner.
- cancel() closes the in-flight request. The runner then reports CANCELLED, not success.
"""

from __future__ import annotations

import base64
import json
import threading
from typing import Any

from ..actions import ActionKind
from ..llm.ollama import CancelToken, Cancelled, ChatOptions, OllamaClient, OllamaError, is_loopback_url
from ..task import Observation

__all__ = ["OllamaPlanner", "PlannerError", "SYSTEM_PROMPT", "is_loopback_url"]

SYSTEM_PROMPT = (
    "You control a Mac for the user. Reply with ONE JSON object: "
    '{"action": {"kind": KIND, ...fields}, "expect": "short description of the screen after the action"}. '
    "KIND is one of: " + ", ".join(k.value for k in ActionKind) + ". Field names: "
    "click_element(target), type_text(text), press_keys(keys, e.g. \"cmd+l\"), scroll(direction up|down, amount 1..20), "
    "open_app(app), focus_app(app), run_command(command: list of strings), read_file(path), "
    "write_file(path, text), delete_file(path), wait(seconds 0..10), done(summary). "
    "Use done when the goal is complete. Do not add other fields. Do not explain outside the JSON."
)


class PlannerError(RuntimeError):
    code = "model_error"


class OllamaPlanner:
    def __init__(self, model: str, base_url: str = "http://127.0.0.1:11434", timeout: float = 30.0,
                 options: ChatOptions | None = None, client: OllamaClient | None = None) -> None:
        if not is_loopback_url(base_url):
            raise PlannerError("the Ollama address must be on this Mac (loopback)")
        if not model.strip():
            raise PlannerError("no model selected")
        self.model = model
        self._client = client or OllamaClient(base_url, timeout=timeout, stall_timeout=timeout)
        self._options = options or ChatOptions()
        self._lock = threading.Lock()
        self._token: CancelToken | None = None
        self._vision: bool | None = None

    def supports_vision(self) -> bool:
        """Whether the chosen model accepts images. Unreachable Ollama counts as no vision."""
        if self._vision is None:
            try:
                self._vision = self._client.supports_vision(self.model)
            except OllamaError:
                self._vision = False
        return self._vision

    def cancel(self) -> None:
        """Stop the request in flight, if any. Safe to call from any thread."""
        with self._lock:
            token = self._token
        if token is not None:
            token.cancel()

    def next_step(self, goal: str, observation: Observation, history: list[str]) -> dict[str, Any]:
        user_message: dict[str, Any] = {"role": "user", "content": json.dumps(
            {"goal": goal, "screen": observation.text[:8000], "history": history[-12:]})}
        if observation.image_png is not None:
            # Fail closed: never send pixels to a model that cannot use them.
            if not self.supports_vision():
                raise PlannerError("a screenshot was provided but the model has no vision capability")
            user_message["images"] = [base64.b64encode(observation.image_png).decode("ascii")]
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, user_message]
        token = CancelToken()
        with self._lock:
            self._token = token
        try:
            content = "".join(self._client.chat_stream(
                self.model, messages, options=self._options, json_format=True, cancel=token))
        except Cancelled:
            raise
        except OllamaError as exc:
            raise PlannerError(str(exc)) from None
        finally:
            with self._lock:
                self._token = None

        try:
            parsed = json.loads(content)
        except (TypeError, json.JSONDecodeError):
            raise PlannerError("the model did not return JSON") from None
        if not isinstance(parsed, dict) or not isinstance(parsed.get("action"), dict):
            raise PlannerError("the model reply has no action object")
        return parsed
