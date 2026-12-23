import threading
from pathlib import Path

import pytest

from friday_engine import (Control, Observation, PolicyConfig, SafetyPolicy, TaskRunner, TaskStatus)


class FakeObserver:
    def __init__(self, screens):
        self.screens = list(screens)
        self.last = self.screens[0]

    def observe(self):
        if self.screens:
            self.last = self.screens.pop(0)
        return Observation(text=self.last, fingerprint=self.last)


class ScriptedPlanner:
    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = 0

    def next_step(self, goal, observation, history):
        self.calls += 1
        if not self.steps:
            raise RuntimeError("planner out of steps")
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


class RecordingExecutor:
    def __init__(self, fail=False):
        self.ran = []
        self.fail = fail

    def execute(self, action):
        if self.fail:
            raise OSError("click failed")
        self.ran.append(action)


class ScreenVerifier:
    """Verifies that the expected text is on the screen."""

    def check(self, expect, after):
        return expect.get("text_visible") in after.text


class AlwaysConfirm:
    def __init__(self, answer=True):
        self.answer = answer
        self.asked = []

    def confirm(self, action, reason):
        self.asked.append(reason)
        return self.answer


def make(tmp_path, planner, observer, *, executor=None, confirmer=None, verifier=None, **kw):
    root = tmp_path / "work"
    root.mkdir(exist_ok=True)
    return TaskRunner(
        policy=SafetyPolicy(PolicyConfig(allowed_roots=[root])),
        observer=observer,
        planner=planner,
        executor=executor or RecordingExecutor(),
        verifier=verifier or ScreenVerifier(),
        confirmer=confirmer or AlwaysConfirm(),
        clock=kw.pop("clock", lambda: 0.0),
        **kw,
    )


def click(target, expect_text):
    return {"action": {"kind": "click_element", "target": target}, "expect": {"text_visible": expect_text}}


def done(summary, expect_text):
    return {"action": {"kind": "done", "summary": summary}, "expect": {"text_visible": expect_text}}


def test_success_only_after_verified_postcondition(tmp_path):
    obs = FakeObserver(["Inbox", "Inbox", "Message 3 opened"])
    planner = ScriptedPlanner([click("#3", "Message 3"), done("opened it", "Message 3")])
    r = make(tmp_path, planner, obs).run("open message 3")
    assert r.status is TaskStatus.DONE
    assert r.steps == 1


def test_done_without_verification_is_not_success(tmp_path):
    obs = FakeObserver(["Inbox", "Inbox", "Inbox", "Inbox"])
    planner = ScriptedPlanner([
        click("#3", "Message 3"),                     # never appears
        {"action": {"kind": "done", "summary": "ok"}},  # no expect at all
        {"action": {"kind": "done", "summary": "ok"}},
        {"action": {"kind": "done", "summary": "ok"}},
    ])
    r = make(tmp_path, planner, obs).run("open message 3")
    assert r.status is TaskStatus.FAILED
    assert r.status is not TaskStatus.DONE


def test_unverified_action_triggers_replan_then_recovers(tmp_path):
    obs = FakeObserver(["Inbox", "Inbox", "Message 3 opened", "Message 3 opened"])
    planner = ScriptedPlanner([click("#9", "Message 3"), click("#3", "Message 3"), done("ok", "Message 3")])
    r = make(tmp_path, planner, obs).run("open message 3")
    assert r.status is TaskStatus.DONE
    assert any("not verified" in h for h in r.history)


def test_policy_denied_action_never_executes(tmp_path):
    ex = RecordingExecutor()
    planner = ScriptedPlanner([{"action": {"kind": "run_command", "command": ["curl", "x"]},
                                "expect": {"text_visible": "x"}}] * 3)
    r = make(tmp_path, planner, FakeObserver(["a"] * 10), executor=ex).run("g")
    assert ex.ran == []
    assert r.status is TaskStatus.BLOCKED


def test_confirmation_declined_never_executes(tmp_path):
    ex = RecordingExecutor()
    conf = AlwaysConfirm(answer=False)
    planner = ScriptedPlanner([{"action": {"kind": "press_keys", "keys": "cmd+q"},
                                "expect": {"text_visible": "x"}}] * 3)
    r = make(tmp_path, planner, FakeObserver(["a"] * 10), executor=ex, confirmer=conf).run("g")
    assert ex.ran == []
    assert conf.asked, "the user must be asked"
    assert r.status is TaskStatus.BLOCKED


def test_confirmation_granted_executes(tmp_path):
    ex = RecordingExecutor()
    conf = AlwaysConfirm(answer=True)
    planner = ScriptedPlanner([
        {"action": {"kind": "press_keys", "keys": "cmd+q"}, "expect": {"text_visible": "Quit"}},
        done("quit", "Quit"),
    ])
    r = make(tmp_path, planner, FakeObserver(["Safari", "Quit", "Quit"]), executor=ex, confirmer=conf).run("g")
    assert ex.ran and r.status is TaskStatus.DONE


def test_invalid_plan_is_rejected_not_executed(tmp_path):
    ex = RecordingExecutor()
    planner = ScriptedPlanner([{"action": {"kind": "shell", "command": "rm -rf ~"}}] * 3)
    r = make(tmp_path, planner, FakeObserver(["a"] * 10), executor=ex).run("g")
    assert ex.ran == []
    assert r.status is TaskStatus.FAILED


def test_planner_exception_fails_closed(tmp_path):
    ex = RecordingExecutor()
    planner = ScriptedPlanner([ConnectionError("ollama down")])
    r = make(tmp_path, planner, FakeObserver(["a"])).run("g")
    assert r.status is TaskStatus.FAILED
    assert ex.ran == []


def test_executor_error_counts_as_failure(tmp_path):
    planner = ScriptedPlanner([click("#1", "x")] * 5)
    r = make(tmp_path, planner, FakeObserver(["a"] * 10), executor=RecordingExecutor(fail=True)).run("g")
    assert r.status is TaskStatus.FAILED
    assert "repeated execution failures" in r.reason


def test_step_budget_stops_the_task(tmp_path):
    planner = ScriptedPlanner([click("#1", "never")] * 50)
    r = make(tmp_path, planner, FakeObserver(["a"] * 100), max_steps=2, max_failures=99).run("g")
    assert r.status is TaskStatus.STOPPED
    assert r.steps == 2


def test_time_budget_stops_the_task(tmp_path):
    ticks = iter([0.0, 0.0, 0.0, 1000.0, 1000.0, 1000.0])
    planner = ScriptedPlanner([click("#1", "never")] * 5)
    r = make(tmp_path, planner, FakeObserver(["a"] * 10), clock=lambda: next(ticks), max_seconds=10).run("g")
    assert r.status is TaskStatus.STOPPED


def test_cancel_by_voice_stops_before_next_action(tmp_path):
    ex = RecordingExecutor()
    planner = ScriptedPlanner([click("#1", "never")] * 5)
    runner = make(tmp_path, planner, FakeObserver(["a"] * 10), executor=ex)
    runner.control(Control.CANCEL)
    r = runner.run("g")
    assert r.status is TaskStatus.CANCELLED
    assert ex.ran == []


def test_pause_then_cancel_from_another_thread(tmp_path):
    ex = RecordingExecutor()
    planner = ScriptedPlanner([click("#1", "never")] * 5)
    runner = make(tmp_path, planner, FakeObserver(["a"] * 10), executor=ex, poll_seconds=0.01)
    runner.control(Control.PAUSE)
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("r", runner.run("g")))
    t.start()
    t.join(0.2)
    assert t.is_alive(), "a paused task must wait"
    assert ex.ran == []
    runner.control(Control.CANCEL)
    t.join(2)
    assert result["r"].status is TaskStatus.CANCELLED
