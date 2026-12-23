"""Remote desktop channel: observer and executor driven over the bridge's JSON-lines protocol.

Linux-testable. A FAKE app answers desktop requests. These tests check the protocol and the
fail-closed paths only; they say nothing about how the real Mac app observes or acts.
"""

import hashlib
import json
import queue
import threading

import pytest

from friday_engine.actions import parse_action
from friday_engine.bridge import Backends, Bridge
from friday_engine.policy import PolicyConfig
from friday_engine.remote import (
    MAX_OBSERVATION_CHARS,
    DesktopChannel,
    DesktopError,
    DesktopTimeout,
    RemoteExecutor,
    RemoteObserver,
)
from friday_engine.task import Observation


class _QueueOut:
    """Bridge output stream. desktop_request lines go to `desk` for the fake app; everything else
    goes to `lines` for the test reader. Two queues so the two readers never steal each other's lines."""

    def __init__(self) -> None:
        self.lines: "queue.Queue[str]" = queue.Queue()
        self.desk: "queue.Queue[str]" = queue.Queue()

    def write(self, text: str) -> None:
        for line in text.splitlines():
            if not line:
                continue
            if json.loads(line).get("event") == "desktop_request":
                self.desk.put(line)
            else:
                self.lines.put(line)

    def flush(self) -> None:
        pass


class FakeApp:
    """Answers desktop_request events the way the Swift app is meant to. Replies are scripted by `handler`."""

    def __init__(self, bridge: Bridge, out: _QueueOut, handler) -> None:
        self.bridge = bridge
        self.out = out
        self.handler = handler  # (op, payload) -> reply dict without req_id
        self.requests: list[dict] = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                line = self.out.desk.get(timeout=0.05)
            except queue.Empty:
                continue
            msg = json.loads(line)
            if msg.get("event") != "desktop_request":
                continue
            self.requests.append(msg)
            reply = self.handler(msg["op"], msg["payload"])
            if reply is None:
                continue  # simulate a silent app: the engine must time out
            reply["req_id"] = msg["req_id"]
            reply["type"] = "desktop_reply"
            self.bridge.handle_line(json.dumps(reply))

    def stop(self) -> None:
        self._stop.set()
        self._t.join(timeout=2)


def _remote_bridge(confirm_timeout=5.0):
    out = _QueueOut()
    bridge = Bridge(out, backends=None, policy_config=PolicyConfig(allowed_roots=[]),
                    confirm_timeout=confirm_timeout, remote_desktop=True)
    return bridge, out


def _channel(handler, timeout=0.5):
    out = _QueueOut()
    bridge = Bridge(out, backends=None, policy_config=PolicyConfig(allowed_roots=[]), remote_desktop=True)
    app = FakeApp(bridge, out, handler)
    return bridge._desktop, app, bridge


# ----- observer -----

def test_observe_round_trip_recomputes_fingerprint_in_python():
    text = "Window: Notes\nButton: Save"
    chan, app, _ = _channel(lambda op, p: {"ok": True, "result": {"text": text, "fingerprint": "forged"}})
    try:
        obs = RemoteObserver(chan, timeout=2).observe()
    finally:
        app.stop()
    assert isinstance(obs, Observation)
    assert obs.text == text
    assert obs.fingerprint == hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    assert obs.fingerprint != "forged"


def test_observe_error_reply_raises_with_app_code():
    chan, app, _ = _channel(lambda op, p: {"ok": False, "error": {"code": "no_screen_permission",
                                                                    "message": "Screen Recording is off"}})
    try:
        with pytest.raises(DesktopError) as info:
            RemoteObserver(chan, timeout=2).observe()
    finally:
        app.stop()
    assert info.value.code == "no_screen_permission"


def test_observe_without_text_is_rejected_not_guessed():
    chan, app, _ = _channel(lambda op, p: {"ok": True, "result": {"fingerprint": "abc"}})
    try:
        with pytest.raises(DesktopError) as info:
            RemoteObserver(chan, timeout=2).observe()
    finally:
        app.stop()
    assert info.value.code == "desktop_bad_reply"


def test_observe_rejects_oversized_text():
    chan, app, _ = _channel(lambda op, p: {"ok": True, "result": {"text": "x" * (MAX_OBSERVATION_CHARS + 1)}})
    try:
        with pytest.raises(DesktopError):
            RemoteObserver(chan, timeout=2).observe()
    finally:
        app.stop()


def test_silent_app_times_out_and_fails_closed():
    chan, app, _ = _channel(lambda op, p: None)  # never answers
    try:
        with pytest.raises(DesktopTimeout):
            RemoteObserver(chan, timeout=0.2).observe()
    finally:
        app.stop()


# ----- executor -----

def test_execute_sends_kind_and_params_exactly():
    seen = {}

    def handler(op, payload):
        seen["op"], seen["payload"] = op, payload
        return {"ok": True, "result": {"performed": True}}

    chan, app, _ = _channel(handler)
    action = parse_action({"kind": "type_text", "text": "hello"})
    try:
        RemoteExecutor(chan, timeout=2).execute(action)
    finally:
        app.stop()
    assert seen == {"op": "execute", "payload": {"kind": "type_text", "params": {"text": "hello"}}}


def test_execute_without_performed_true_raises():
    chan, app, _ = _channel(lambda op, p: {"ok": True, "result": {"performed": False}})
    try:
        with pytest.raises(DesktopError):
            RemoteExecutor(chan, timeout=2).execute(parse_action({"kind": "type_text", "text": "x"}))
    finally:
        app.stop()


def test_execute_error_reply_raises():
    chan, app, _ = _channel(lambda op, p: {"ok": False, "error": {"code": "no_accessibility",
                                                                    "message": "Accessibility is off"}})
    try:
        with pytest.raises(DesktopError) as info:
            RemoteExecutor(chan, timeout=2).execute(parse_action({"kind": "type_text", "text": "x"}))
    finally:
        app.stop()
    assert info.value.code == "no_accessibility"


# ----- bridge routing -----

def test_unsolicited_desktop_reply_is_refused_and_changes_nothing():
    out = _QueueOut()
    bridge = Bridge(out, backends=None, remote_desktop=True)
    bridge.handle_line(json.dumps({"type": "desktop_reply", "req_id": "d99", "ok": True, "result": {}}))
    reply = json.loads(out.lines.get(timeout=2))
    assert reply["ok"] is False and reply["error"]["code"] == "no_such_desktop_request"


def test_desktop_reply_without_remote_mode_is_refused():
    out = _QueueOut()
    bridge = Bridge(out, backends=None)
    bridge.handle_line(json.dumps({"type": "desktop_reply", "req_id": "d1", "ok": True, "result": {}}))
    reply = json.loads(out.lines.get(timeout=2))
    assert reply["error"]["code"] == "no_such_desktop_request"


def test_start_task_still_refused_without_remote_mode_or_backends():
    out = _QueueOut()
    bridge = Bridge(out, backends=None)
    bridge.handle_line(json.dumps({"id": "1", "type": "start_task", "goal": "open notes"}))
    reply = json.loads(out.lines.get(timeout=2))
    assert reply["error"]["code"] == "no_desktop_backend"


# ----- full task through the bridge, with a fake app and a scripted planner -----

class _ScriptedPlanner:
    def __init__(self):
        self.calls = 0

    def next_step(self, goal, observation, history):
        self.calls += 1
        if "saved" in observation.text:
            return {"action": {"kind": "done", "summary": "note saved"}, "expect": {"text_contains": "saved"}}
        return {"action": {"kind": "type_text", "text": "saved"}, "expect": {"text_contains": "saved"}}


class _Verifier:
    def check(self, expect, after):
        return expect.get("text_contains", "") in after.text


def test_full_task_runs_through_remote_observer_and_executor_to_done():
    state = {"acted": False}

    def handler(op, payload):
        if op == "observe":
            return {"ok": True, "result": {"text": "saved" if state["acted"] else "untitled"}}
        if op == "execute":
            state["acted"] = True
            return {"ok": True, "result": {"performed": True}}
        return {"ok": False, "error": {"code": "unknown_op", "message": op}}

    out = _QueueOut()
    backends = Backends(observer=None, planner=_ScriptedPlanner(), executor=None, verifier=_Verifier())
    bridge = Bridge(out, backends=backends, policy_config=PolicyConfig(allowed_roots=[]), remote_desktop=True)
    app = FakeApp(bridge, out, handler)
    try:
        start = json.loads(_reply_line(bridge, out, {"id": "1", "type": "start_task", "goal": "save the note"}))
        assert start["ok"] is True
        terminal = _wait_for_terminal(out)
    finally:
        app.stop()
    assert terminal["status"] == "done"
    assert state["acted"] is True
    ops = [r["op"] for r in app.requests]
    assert "execute" in ops and "observe" in ops


def test_full_task_fails_closed_when_app_never_answers():
    def handler(op, payload):
        return None  # silent app

    out = _QueueOut()
    backends = Backends(observer=None, planner=_ScriptedPlanner(), executor=None, verifier=_Verifier())
    bridge = Bridge(out, backends=backends, policy_config=PolicyConfig(allowed_roots=[]), remote_desktop=True)
    app = FakeApp(bridge, out, handler)
    try:
        _reply_line(bridge, out, {"id": "1", "type": "start_task", "goal": "save the note"})
        terminal = _wait_for_terminal(out, timeout=30)
    finally:
        app.stop()
    assert terminal["status"] in ("failed", "stopped", "blocked")
    assert terminal["status"] != "done"


def _reply_line(bridge, out, request):
    """Send one request and return the reply line carrying its id, skipping any events before it."""
    bridge.handle_line(json.dumps(request))
    while True:
        msg = json.loads(out.lines.get(timeout=5))
        if msg.get("id") == request["id"]:
            return json.dumps(msg)


def _wait_for_terminal(out, timeout=15):
    """Read engine lines until a task_update with a terminal status arrives."""
    terminal = {"done", "cancelled", "stopped", "blocked", "failed"}
    while True:
        msg = json.loads(out.lines.get(timeout=timeout))
        if msg.get("event") == "task_update" and msg.get("status") in terminal:
            return msg


# ----- executor routing: only GUI actions reach the app -----

@pytest.mark.parametrize("raw", [
    {"kind": "run_command", "command": ["ls"]},
    {"kind": "read_file", "path": "/tmp/x"},
    {"kind": "write_file", "path": "/tmp/x", "text": "a"},
    {"kind": "delete_file", "path": "/tmp/x"},
])
def test_file_and_shell_actions_never_reach_the_app(raw):
    sent = []
    chan, app, _ = _channel(lambda op, p: sent.append(p) or {"ok": True, "result": {"performed": True}})
    try:
        with pytest.raises(DesktopError) as info:
            RemoteExecutor(chan, timeout=2).execute(parse_action(raw))
    finally:
        app.stop()
    assert info.value.code == "not_app_action"
    assert sent == []


def test_wait_is_handled_locally_without_asking_the_app():
    slept = []
    sent = []
    chan, app, _ = _channel(lambda op, p: sent.append(p) or {"ok": True, "result": {"performed": True}})
    try:
        RemoteExecutor(chan, timeout=2, sleep=slept.append).execute(parse_action({"kind": "wait", "seconds": 1.5}))
    finally:
        app.stop()
    assert slept == [1.5]
    assert sent == []


def test_main_with_non_loopback_planner_refuses_tasks_and_does_not_crash(monkeypatch, capsys):
    import io
    import sys

    from friday_engine import bridge as bridge_module

    feed = io.StringIO('{"id":"1","type":"start_task","goal":"x"}\n{"id":"2","type":"shutdown"}\n')
    monkeypatch.setattr(sys, "stdin", feed)
    code = bridge_module.main(["--remote-desktop", "--model", "llama3", "--ollama-url", "http://example.com:11434"])
    assert code == 0
    out = capsys.readouterr()
    assert "no_desktop_backend" in out.out
    assert "planner unavailable" in out.err


def test_every_confirmation_emits_one_resolution_event_including_timeout():
    import io
    out = _QueueOut()
    bridge = Bridge(out, backends=None, policy_config=PolicyConfig(allowed_roots=[]), confirm_timeout=0.05)
    from friday_engine.actions import parse_action as _parse
    allowed = bridge._confirmer.confirm(_parse({"kind": "delete_file", "path": "/tmp/x"}), "delete")
    assert allowed is False
    events = []
    while True:
        try:
            events.append(json.loads(out.lines.get(timeout=0.2)))
        except queue.Empty:
            break
    resolved = [e for e in events if e.get("event") == "confirm_resolved"]
    assert len(resolved) == 1 and resolved[0]["timed_out"] is True and resolved[0]["allowed"] is False
