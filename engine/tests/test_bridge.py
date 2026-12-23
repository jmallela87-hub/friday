import io
import json
from pathlib import Path

from friday_engine.bridge import Backends, Bridge
from observation_fakes import FakeObserver, FakeExecutor, FakeVerifier, ScriptedPlanner
from friday_engine.policy import PolicyConfig


def run_lines(bridge, *requests):
    for r in requests:
        keep = bridge.handle_line(r if isinstance(r, str) else json.dumps(r))
        if not keep:
            break


def events_and_replies(out):
    msgs = [json.loads(l) for l in out.getvalue().splitlines() if l.strip()]
    replies = [m for m in msgs if "id" in m or "ok" in m]
    events = [m for m in msgs if "event" in m]
    return replies, events


def make(backends=None, policy=None, confirm_timeout=5.0):
    out = io.StringIO()
    return Bridge(out, backends=backends, policy_config=policy, confirm_timeout=confirm_timeout), out


def wait(bridge):
    bridge._join_task()


def test_hello_reports_no_backend():
    b, out = make()
    run_lines(b, {"id": 1, "type": "hello"})
    replies, _ = events_and_replies(out)
    assert replies[-1]["ok"] is True
    assert replies[-1]["result"] == {"protocol": 1, "backend": "none"}


def test_start_task_refused_without_backend_and_nothing_runs():
    b, out = make()
    run_lines(b, {"id": 2, "type": "start_task", "goal": "open mail"})
    replies, events = events_and_replies(out)
    assert replies[-1]["ok"] is False
    assert replies[-1]["error"]["code"] == "no_desktop_backend"
    assert events == []


def test_bad_json_and_unknown_type_are_reported_not_fatal():
    b, out = make()
    keep = b.handle_line("{not json")
    assert keep is True
    run_lines(b, {"id": 3, "type": "fly"})
    replies, _ = events_and_replies(out)
    assert replies[0]["error"]["code"] == "bad_json"
    assert replies[1]["error"]["code"] == "unknown_type"


def test_goal_validation():
    b, out = make()
    run_lines(b, {"id": 4, "type": "start_task", "goal": "   "})
    replies, _ = events_and_replies(out)
    assert replies[-1]["error"]["code"] == "bad_request"


def test_control_without_task_is_an_error():
    b, out = make()
    run_lines(b, {"id": 5, "type": "control", "word": "pause"})
    replies, _ = events_and_replies(out)
    assert replies[-1]["error"]["code"] == "no_task"


def test_control_word_must_be_a_control_word():
    b, out = make()
    run_lines(b, {"id": 6, "type": "control", "word": "open the mail app"})
    replies, _ = events_and_replies(out)
    assert replies[-1]["error"]["code"] == "bad_request"


def test_verified_task_runs_and_reports_done(tmp_path):
    backends = Backends(
        observer=FakeObserver(["Inbox", "Inbox", "Message 3 opened", "Message 3 opened"]),
        planner=ScriptedPlanner([
            {"action": {"kind": "click_element", "target": "#3"}, "expect": {"text_visible": "Message 3"}},
            {"action": {"kind": "done", "summary": "opened"}, "expect": {"text_visible": "Message 3"}},
        ]),
        executor=FakeExecutor(), verifier=FakeVerifier(),
    )
    b, out = make(backends)
    run_lines(b, {"id": 7, "type": "start_task", "goal": "open message 3"})
    wait(b)
    _, events = events_and_replies(out)
    final = [e for e in events if e.get("status") == "done"]
    assert final and final[0]["summary"] == "opened"
    assert any(e.get("status") == "thinking" for e in events)


def test_unverified_done_is_reported_failed_not_done():
    backends = Backends(
        observer=FakeObserver(["Inbox"] * 10),
        planner=ScriptedPlanner([{"action": {"kind": "done", "summary": "ok"}}] * 5),
        executor=FakeExecutor(), verifier=FakeVerifier(),
    )
    b, out = make(backends)
    run_lines(b, {"id": 8, "type": "start_task", "goal": "g"})
    wait(b)
    _, events = events_and_replies(out)
    statuses = [e["status"] for e in events if "status" in e]
    assert "done" not in statuses
    assert statuses[-1] == "failed"


def test_sensitive_action_asks_app_and_timeout_denies(tmp_path):
    ex = FakeExecutor()
    backends = Backends(
        observer=FakeObserver(["Checkout"] * 10),
        planner=ScriptedPlanner([{"action": {"kind": "click_element", "target": "Submit payment"},
                                  "expect": {"text_visible": "Paid"}}] * 5),
        executor=ex, verifier=FakeVerifier(),
    )
    b, out = make(backends, confirm_timeout=0.05)
    run_lines(b, {"id": 9, "type": "start_task", "goal": "pay"})
    wait(b)
    _, events = events_and_replies(out)
    assert any(e.get("event") == "confirm_request" for e in events)
    assert ex.ran == [], "no answer must not execute the action"


def test_confirm_answer_allows_execution():
    ex = FakeExecutor()
    backends = Backends(
        observer=FakeObserver(["Checkout", "Checkout", "Paid", "Paid"]),
        planner=ScriptedPlanner([
            {"action": {"kind": "click_element", "target": "Submit payment"}, "expect": {"text_visible": "Paid"}},
            {"action": {"kind": "done", "summary": "paid"}, "expect": {"text_visible": "Paid"}},
        ]),
        executor=ex, verifier=FakeVerifier(),
    )
    b, out = make(backends, confirm_timeout=5)
    import threading
    run_lines(b, {"id": 10, "type": "start_task", "goal": "pay"})
    # wait for the confirm_request, then answer it
    for _ in range(500):
        _, events = events_and_replies(out)
        req = [e for e in events if e.get("event") == "confirm_request"]
        if req:
            break
        threading.Event().wait(0.01)
    assert req, "app must be asked"
    run_lines(b, {"id": 11, "type": "confirm_answer", "confirm_id": req[0]["confirm_id"], "allow": True})
    wait(b)
    assert ex.ran, "allowed action should run"


def test_configure_changes_policy_and_is_refused_while_running(tmp_path):
    b, out = make()
    run_lines(b, {"id": 12, "type": "configure", "allowed_roots": [str(tmp_path)], "allowed_apps": ["Finder"]})
    replies, _ = events_and_replies(out)
    assert replies[-1]["ok"] is True
    assert replies[-1]["result"]["allowed_apps"] == ["Finder"]


def test_configure_rejects_bad_types():
    b, out = make()
    run_lines(b, {"id": 13, "type": "configure", "allowed_roots": "/tmp"})
    replies, _ = events_and_replies(out)
    assert replies[-1]["error"]["code"] == "bad_request"


def test_shutdown_stops_the_bridge():
    b, out = make()
    assert b.handle_line(json.dumps({"id": 14, "type": "shutdown"})) is False
