"""JSON-lines bridge between the macOS app and the engine.

Transport: one JSON object per line on stdin (requests) and stdout (responses
and events). stderr is for diagnostics only. The engine stays the enforcement
authority: the app can ask for tasks, controls and settings, but policy is
checked here, never in Swift.

Without a configured desktop backend (observer, planner, executor, verifier),
`start_task` is refused with `no_desktop_backend`. Nothing is simulated.
"""

from __future__ import annotations

import json
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, IO, Optional

from .actions import Action, ActionError, parse_action
from .control import Control, parse_control
from .policy import PolicyConfig, SafetyPolicy, Verdict
from .remote import DesktopChannel, RemoteExecutor, RemoteObserver
from .task import Observation, TaskRunner, TaskStatus

PROTOCOL_VERSION = 1
CONFIRM_TIMEOUT_SECONDS = 120.0


@dataclass
class Backends:
    """Python-side parts. With remote_desktop=True, observer and executor may be None:
    the app supplies them over the desktop channel instead."""
    observer: Any
    planner: Any
    executor: Any
    verifier: Any


class BridgeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RemoteConfirmer:
    """Asks the app to confirm a sensitive action. Times out to DENY (fail closed)."""

    def __init__(self, bridge: "Bridge", timeout: float) -> None:
        self._bridge = bridge
        self._timeout = timeout
        self._lock = threading.Lock()
        self._waiting: dict[str, tuple[threading.Event, list[bool]]] = {}
        self._counter = 0

    def confirm(self, action: Action, reason: str) -> bool:
        with self._lock:
            self._counter += 1
            cid = f"c{self._counter}"
            event, box = threading.Event(), [False]
            self._waiting[cid] = (event, box)
        self._bridge.emit({"event": "confirm_request", "confirm_id": cid,
                           "action": action.kind.value, "params": action.params, "reason": reason})
        answered = event.wait(self._timeout)
        with self._lock:
            self._waiting.pop(cid, None)
        allowed = answered and box[0]
        # Every confirmation ends with exactly one resolution event, so the app never shows a
        # sheet for an answer the engine has already settled (voice answer or timeout).
        self._bridge.emit({"event": "confirm_resolved", "confirm_id": cid,
                           "allowed": allowed, "timed_out": not answered})
        return allowed

    def answer_latest(self, allow: bool) -> str:
        """Answer the only pending confirmation. Voice has no ID, so with zero or several pending
        confirmations this refuses and changes nothing. Returns 'answered', 'none_pending' or 'ambiguous'."""
        with self._lock:
            if not self._waiting:
                return "none_pending"
            if len(self._waiting) > 1:
                return "ambiguous"
            cid = next(iter(self._waiting))
        return "answered" if self.answer(cid, allow) else "none_pending"

    def answer(self, cid: str, allow: bool) -> bool:
        with self._lock:
            entry = self._waiting.get(cid)
        if entry is None:
            return False
        entry[1][0] = bool(allow)
        entry[0].set()
        return True


class Bridge:
    def __init__(self, out: IO[str], backends: Optional[Backends] = None,
                 policy_config: Optional[PolicyConfig] = None,
                 confirm_timeout: float = CONFIRM_TIMEOUT_SECONDS,
                 remote_desktop: bool = False, want_screenshots: bool = False) -> None:
        self._out = out
        self._write_lock = threading.Lock()
        self._backends = backends
        self._policy_config = policy_config or PolicyConfig()
        self._confirmer = RemoteConfirmer(self, confirm_timeout)
        self._desktop: Optional[DesktopChannel] = DesktopChannel(self.emit) if remote_desktop else None
        self._want_screenshots = want_screenshots
        self._runner: Optional[TaskRunner] = None
        self._task_id: Optional[str] = None
        self._task_thread: Optional[threading.Thread] = None
        self._task_status = "idle"
        self._state_lock = threading.Lock()

    # ----- output -----
    def emit(self, obj: dict[str, Any]) -> None:
        line = json.dumps(obj, ensure_ascii=False)
        with self._write_lock:
            self._out.write(line + "\n")
            self._out.flush()

    def _reply(self, req_id: Any, *, ok: bool, result: Any = None, error: BridgeError | None = None) -> None:
        msg: dict[str, Any] = {"id": req_id, "ok": ok}
        if ok:
            msg["result"] = result
        else:
            msg["error"] = {"code": error.code, "message": error.message}
        self.emit(msg)

    # ----- input -----
    def handle_line(self, line: str) -> bool:
        """Handle one request line. Returns False when the bridge should shut down."""
        line = line.strip()
        if not line:
            return True
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            self._reply(None, ok=False, error=BridgeError("bad_json", "request is not valid JSON"))
            return True
        if not isinstance(req, dict) or not isinstance(req.get("type"), str):
            self._reply(None, ok=False, error=BridgeError("bad_request", "request needs a string 'type'"))
            return True
        req_id = req.get("id")
        kind = req["type"]
        if kind == "desktop_reply":
            # A reply to an engine request, not a request itself: it never gets a reply.
            if self._desktop is None or not self._desktop.deliver(req):
                self._reply(None, ok=False, error=BridgeError("no_such_desktop_request",
                                                              "no desktop request is waiting for that reply"))
            return True
        if kind == "shutdown":
            self._cancel_task()
            self._reply(req_id, ok=True, result={"stopping": True})
            return False
        handler = {
            "hello": self._hello,
            "status": self._status,
            "start_task": self._start_task,
            "control": self._control,
            "configure": self._configure,
            "confirm_answer": self._confirm_answer,
        }.get(kind)
        if handler is None:
            self._reply(req_id, ok=False, error=BridgeError("unknown_type", f"unknown request type: {kind}"))
            return True
        try:
            result = handler(req)
        except BridgeError as exc:
            self._reply(req_id, ok=False, error=exc)
        except Exception as exc:  # never crash the bridge on one bad request
            self._reply(req_id, ok=False, error=BridgeError("internal", type(exc).__name__))
        else:
            self._reply(req_id, ok=True, result=result)
        return True

    def run(self, stdin: IO[str]) -> None:
        self.emit({"event": "ready", "protocol": PROTOCOL_VERSION})
        for line in stdin:
            if not self.handle_line(line):
                break
        self._join_task()

    # ----- handlers -----
    def _hello(self, req: dict) -> dict:
        return {"protocol": PROTOCOL_VERSION, "backend": "configured" if self._backends else "none"}

    def _status(self, req: dict) -> dict:
        with self._state_lock:
            return {"task_id": self._task_id, "task_status": self._task_status,
                    "backend": "configured" if self._backends else "none"}

    def _start_task(self, req: dict) -> dict:
        goal = req.get("goal")
        if not isinstance(goal, str) or not goal.strip() or len(goal) > 500:
            raise BridgeError("bad_request", "goal must be 1..500 characters")
        observer, executor = self._desktop_parts()
        if self._backends is None or observer is None or executor is None:
            raise BridgeError("no_desktop_backend",
                              "Screen observation and computer control are not connected in this build.")
        with self._state_lock:
            if self._task_thread is not None and self._task_thread.is_alive():
                raise BridgeError("task_already_running", "a task is already running")
            task_id = uuid.uuid4().hex[:12]
            policy = SafetyPolicy(self._policy_config)
            b = self._backends
            runner = TaskRunner(policy=policy, observer=observer,
                                planner=_ReportingPlanner(b.planner, self, task_id),
                                executor=executor, verifier=b.verifier, confirmer=self._confirmer)
            self._runner, self._task_id, self._task_status = runner, task_id, "running"
            self._task_thread = threading.Thread(target=self._run_task, args=(task_id, goal, runner),
                                                 daemon=True)
            self._task_thread.start()
        self.emit({"event": "task_update", "task_id": task_id, "status": "running", "detail": "started"})
        return {"task_id": task_id}

    def _desktop_parts(self) -> tuple[Any, Any]:
        if self._desktop is not None:
            return RemoteObserver(self._desktop, want_screenshot=self._want_screenshots), RemoteExecutor(self._desktop)
        if self._backends is None:
            return None, None
        return self._backends.observer, self._backends.executor

    def _run_task(self, task_id: str, goal: str, runner: TaskRunner) -> None:
        result = runner.run(goal)
        with self._state_lock:
            self._task_status = result.status.value
            self._runner = None
        self.emit({"event": "task_update", "task_id": task_id, "status": result.status.value,
                   "detail": result.reason, "code": result.code, "steps": result.steps,
                   "summary": result.summary, "history": result.history[-20:]})

    def _control(self, req: dict) -> dict:
        word = parse_control(str(req.get("word", "")))
        if word is None:
            raise BridgeError("bad_request", "word is not a FRIDAY control word")
        if word in (Control.CONFIRM, Control.DENY):
            # Only meaningful while a confirmation is pending; never applies to the task itself.
            outcome = self._confirmer.answer_latest(word is Control.CONFIRM)
            if outcome == "none_pending":
                raise BridgeError("no_pending_confirmation", "there is no confirmation waiting for an answer")
            if outcome == "ambiguous":
                raise BridgeError("ambiguous_confirmation",
                                  "more than one confirmation is waiting; answer it with its button")
            return {"applied": word.value}
        if word in (Control.SLEEP, Control.DISABLE, Control.REPEAT):
            raise BridgeError("not_supported", f"'{word.value}' is not implemented by the engine yet")
        with self._state_lock:
            runner = self._runner
        if runner is None:
            raise BridgeError("no_task", "no task is running")
        runner.control(word)
        return {"applied": word.value}

    def _configure(self, req: dict) -> dict:
        with self._state_lock:
            if self._runner is not None:
                raise BridgeError("task_already_running", "change settings after the task ends")
            roots = req.get("allowed_roots", [str(p) for p in self._policy_config.allowed_roots])
            apps = req.get("allowed_apps", sorted(self._policy_config.allowed_apps))
            if not isinstance(roots, list) or not all(isinstance(r, str) for r in roots):
                raise BridgeError("bad_request", "allowed_roots must be a list of paths")
            if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
                raise BridgeError("bad_request", "allowed_apps must be a list of names")
            self._policy_config = PolicyConfig(
                allowed_roots=[Path(r).expanduser() for r in roots],
                allowed_commands=self._policy_config.allowed_commands,
                allowed_apps=frozenset(apps),
            )
        return {"allowed_roots": roots, "allowed_apps": sorted(apps)}

    def _confirm_answer(self, req: dict) -> dict:
        cid = req.get("confirm_id")
        if not isinstance(cid, str):
            raise BridgeError("bad_request", "confirm_id is required")
        matched = self._confirmer.answer(cid, req.get("allow") is True)
        if not matched:
            raise BridgeError("no_such_confirmation", "that confirmation already ended")
        return {"recorded": True}

    # ----- lifecycle -----
    def _cancel_task(self) -> None:
        with self._state_lock:
            runner = self._runner
        if runner is not None:
            runner.control(Control.CANCEL)
        self._join_task()

    def _join_task(self) -> None:
        t = self._task_thread
        if t is not None:
            t.join(timeout=10)


class _ReportingPlanner:
    """Wraps the planner so each planning step is reported to the app."""

    def __init__(self, planner: Any, bridge: Bridge, task_id: str) -> None:
        self._planner = planner
        self._bridge = bridge
        self._task_id = task_id
        self._n = 0

    def next_step(self, goal: str, observation: Observation, history: list[str]) -> dict[str, Any]:
        self._n += 1
        self._bridge.emit({"event": "task_update", "task_id": self._task_id, "status": "thinking",
                           "detail": f"planning step {self._n}"})
        return self._planner.next_step(goal, observation, history)


def main(argv: list[str] | None = None) -> int:
    """Entry point: `python3 -m friday_engine.bridge`.

    start_task needs a planner (a local Ollama model, named explicitly with --model or
    FRIDAY_MODEL; nothing is picked silently) and the remote desktop channel (--remote-desktop),
    so the Mac app supplies observation and control. Without both, start_task is refused.
    """
    import argparse
    import os

    from .adapters.ollama_planner import OllamaPlanner, PlannerError
    from .verify import TextVerifier

    parser = argparse.ArgumentParser(prog="friday_engine.bridge")
    parser.add_argument("--remote-desktop", action="store_true",
                        help="observation and control come from the Mac app over the bridge")
    parser.add_argument("--model", default=os.environ.get("FRIDAY_MODEL", ""),
                        help="installed Ollama model tag to plan with (or set FRIDAY_MODEL)")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = parser.parse_args(argv)

    backends = None
    want_screenshots = False
    if args.remote_desktop and args.model.strip():
        try:
            planner = OllamaPlanner(args.model, base_url=args.ollama_url)
        except PlannerError as exc:  # e.g. a non-loopback address: refuse tasks, do not crash
            print(f"planner unavailable: {exc}", file=sys.stderr)
        else:
            backends = Backends(observer=None, planner=planner, executor=None, verifier=TextVerifier())
            # Ask the app for screenshots only when the chosen model can use them.
            want_screenshots = planner.supports_vision()
    bridge = Bridge(out=sys.stdout, backends=backends, remote_desktop=args.remote_desktop,
                    want_screenshots=want_screenshots)
    bridge.run(sys.stdin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
