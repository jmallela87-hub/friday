"""Voice Confirm/Deny routing and refusals in the bridge. Linux-testable; no macOS involved."""

import io
import json
import threading
import time

from friday_engine.actions import parse_action
from friday_engine.bridge import Bridge, RemoteConfirmer
from friday_engine.policy import PolicyConfig


def _bridge():
    out = io.StringIO()
    return Bridge(out, backends=None, policy_config=PolicyConfig(allowed_roots=[]), confirm_timeout=5.0), out


def _reply(bridge, out, request):
    bridge.handle_line(json.dumps(request))
    return json.loads(out.getvalue().strip().splitlines()[-1])


def _start_pending(bridge):
    """Start a confirmation that waits, the way a sensitive action would. Returns (thread, result box)."""
    action = parse_action({"kind": "delete_file", "path": "/tmp/example.txt"})
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("v", bridge._confirmer.confirm(action, "delete")))
    t.start()
    for _ in range(200):
        if bridge._confirmer._waiting:
            break
        time.sleep(0.01)
    return t, box


def test_confirm_with_nothing_pending_is_refused_and_changes_nothing():
    bridge, out = _bridge()
    reply = _reply(bridge, out, {"id": "1", "type": "control", "word": "confirm"})
    assert reply["ok"] is False and reply["error"]["code"] == "no_pending_confirmation"


def test_voice_confirm_answers_the_single_pending_confirmation():
    bridge, out = _bridge()
    t, box = _start_pending(bridge)
    reply = _reply(bridge, out, {"id": "2", "type": "control", "word": "confirm"})
    t.join(timeout=5)
    assert reply["ok"] is True and reply["result"] == {"applied": "confirm"}
    assert box["v"] is True


def test_voice_deny_answers_the_single_pending_confirmation_with_no():
    bridge, out = _bridge()
    t, box = _start_pending(bridge)
    reply = _reply(bridge, out, {"id": "3", "type": "control", "word": "deny"})
    t.join(timeout=5)
    assert reply["ok"] is True
    assert box["v"] is False


def test_voice_answer_is_refused_when_two_confirmations_are_pending():
    bridge, out = _bridge()
    confirmer: RemoteConfirmer = bridge._confirmer
    a = parse_action({"kind": "delete_file", "path": "/tmp/a"})
    b = parse_action({"kind": "delete_file", "path": "/tmp/b"})
    results = {}
    threads = [threading.Thread(target=lambda k, act: results.setdefault(k, confirmer.confirm(act, "r")),
                                args=(k, act)) for k, act in (("a", a), ("b", b))]
    for t in threads:
        t.start()
    for _ in range(200):
        if len(confirmer._waiting) == 2:
            break
        time.sleep(0.01)
    reply = _reply(bridge, out, {"id": "4", "type": "control", "word": "confirm"})
    assert reply["ok"] is False and reply["error"]["code"] == "ambiguous_confirmation"
    assert len(confirmer._waiting) == 2  # nothing was answered by the ambiguous voice command
    for cid in list(confirmer._waiting):
        confirmer.answer(cid, False)
    for t in threads:
        t.join(timeout=5)
    assert results == {"a": False, "b": False}


def test_sleep_disable_repeat_are_reported_as_not_implemented_not_ignored():
    bridge, out = _bridge()
    for word in ("sleep", "disable friday", "repeat that"):
        reply = _reply(bridge, out, {"id": word, "type": "control", "word": word})
        assert reply["ok"] is False and reply["error"]["code"] == "not_supported", word


def test_pause_still_needs_a_running_task():
    bridge, out = _bridge()
    reply = _reply(bridge, out, {"id": "5", "type": "control", "word": "pause"})
    assert reply["error"]["code"] == "no_task"
