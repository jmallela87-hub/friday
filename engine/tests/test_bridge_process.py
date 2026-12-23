"""Runs the bridge as the Swift app does: a child process, JSON lines on stdin and stdout."""

import json
import os
import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]


def run_bridge(lines, timeout=20):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    payload = "".join(
        (line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines
    )
    proc = subprocess.run(
        [sys.executable, "-m", "friday_engine.bridge"],
        input=payload, capture_output=True, text=True, cwd=ENGINE_DIR, env=env, timeout=timeout,
    )
    msgs = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
    return proc.returncode, msgs, proc.stderr


def test_process_announces_ready_and_answers_hello_then_shuts_down():
    code, msgs, err = run_bridge([
        {"id": "r1", "type": "hello"},
        {"id": "shutdown", "type": "shutdown"},
    ])
    assert code == 0, err
    assert msgs[0] == {"event": "ready", "protocol": 1}
    hello = next(m for m in msgs if m.get("id") == "r1")
    assert hello["ok"] is True
    assert hello["result"] == {"protocol": 1, "backend": "none"}


def test_process_refuses_tasks_without_a_backend_and_reports_it_as_a_code():
    code, msgs, _ = run_bridge([
        {"id": "r2", "type": "start_task", "goal": "open mail"},
        {"id": "shutdown", "type": "shutdown"},
    ])
    assert code == 0
    reply = next(m for m in msgs if m.get("id") == "r2")
    assert reply["ok"] is False
    assert reply["error"]["code"] == "no_desktop_backend"
    assert not any(m.get("event") == "task_update" for m in msgs)


def test_process_accepts_settings_and_reports_them_back():
    code, msgs, _ = run_bridge([
        {"id": "r3", "type": "configure", "allowed_roots": ["/tmp"], "allowed_apps": ["Finder"]},
        {"id": "shutdown", "type": "shutdown"},
    ])
    reply = next(m for m in msgs if m.get("id") == "r3")
    assert reply["ok"] is True
    assert reply["result"] == {"allowed_roots": ["/tmp"], "allowed_apps": ["Finder"]}


def test_process_rejects_non_object_json_as_bad_request():
    _, msgs, _ = run_bridge([
        '"just a string"',
        {"id": "shutdown", "type": "shutdown"},
    ])
    assert any(m.get("error", {}).get("code") == "bad_request" for m in msgs)


def test_process_survives_garbage_and_keeps_serving():
    proc_code, msgs, _ = run_bridge([
        "this is not json",
        {"id": "r4", "type": "hello"},
        {"id": "shutdown", "type": "shutdown"},
    ])
    assert proc_code == 0
    assert any(m.get("error", {}).get("code") == "bad_json" for m in msgs)
    assert any(m.get("id") == "r4" and m.get("ok") is True for m in msgs)
