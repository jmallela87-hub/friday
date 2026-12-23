"""Screenshot transport contract, result codes, and the vision gate. Linux-testable, no macOS, no real model."""

import base64
import hashlib
import time

import pytest

from friday_engine.actions import parse_action
from friday_engine.adapters.ollama_planner import OllamaPlanner, PlannerError
from friday_engine.llm.ollama import OllamaError
from friday_engine.policy import PolicyConfig, SafetyPolicy
from friday_engine.remote import DesktopError, RemoteObserver, parse_screenshot
from friday_engine.task import Observation, TaskRunner, TaskStatus

PNG = b"\x89PNG\r\n\x1a\n" + b"fake-image-body"


def _shot(png=PNG, **overrides):
    shot = {
        "format": "png", "encoding": "base64",
        "data": base64.b64encode(png).decode("ascii"),
        "sha256": hashlib.sha256(png).hexdigest(),
        "width": 1280, "height": 800, "captured_at": time.time(),
    }
    shot.update(overrides)
    return shot


def test_valid_screenshot_is_accepted():
    raw, captured = parse_screenshot(_shot(), time.time())
    assert raw == PNG and captured > 0


@pytest.mark.parametrize("override", [
    {"sha256": "0" * 64},                     # checksum mismatch
    {"encoding": "hex"},                      # wrong encoding
    {"format": "jpeg"},                       # wrong format
    {"data": "not base64!!"},                 # invalid base64
    {"width": 0},                             # out of range
    {"height": True},                         # bool is not an int here
    {"captured_at": None},                    # no capture time
])
def test_malformed_screenshots_are_refused(override):
    with pytest.raises(DesktopError):
        parse_screenshot(_shot(**override), time.time())


def test_non_png_bytes_are_refused_even_with_matching_checksum():
    body = b"GIF89a-not-png"
    with pytest.raises(DesktopError):
        parse_screenshot(_shot(png=body), time.time())


def test_stale_screenshot_is_refused_with_its_own_code():
    with pytest.raises(DesktopError) as info:
        parse_screenshot(_shot(captured_at=time.time() - 60), time.time())
    assert info.value.code == "stale_screenshot"


def test_oversized_screenshot_is_refused():
    big = b"\x89PNG\r\n\x1a\n" + b"x" * (4 * 1024 * 1024 + 1)
    with pytest.raises(DesktopError):
        parse_screenshot(_shot(png=big), time.time())


class _ReplyChannel:
    """Stands in for DesktopChannel: returns a fixed observe result and records the payload."""

    def __init__(self, result):
        self.result = result
        self.payloads = []

    def call(self, op, payload, timeout):
        self.payloads.append((op, payload))
        return self.result


def test_text_only_observation_asks_for_no_screenshot():
    chan = _ReplyChannel({"text": "Window: Notes"})
    obs = RemoteObserver(chan, want_screenshot=False).observe()
    assert chan.payloads == [("observe", {"screenshot": False})]
    assert obs.image_png is None and obs.captured_at is None


def test_requested_screenshot_missing_from_reply_is_an_explicit_error():
    chan = _ReplyChannel({"text": "Window: Notes"})
    with pytest.raises(DesktopError) as info:
        RemoteObserver(chan, want_screenshot=True).observe()
    assert info.value.code == "screenshot_unavailable"


def test_requested_screenshot_is_attached_and_changes_the_fingerprint():
    text_only = RemoteObserver(_ReplyChannel({"text": "Notes"})).observe().fingerprint
    chan = _ReplyChannel({"text": "Notes", "screenshot": _shot()})
    obs = RemoteObserver(chan, want_screenshot=True).observe()
    assert obs.image_png == PNG
    assert obs.fingerprint != text_only


# ----- result codes from the task loop -----

class _Confirm:
    def confirm(self, action, reason):
        return True


class _Verify:
    def check(self, expect, after):
        return True


class _Exec:
    def execute(self, action):
        raise DesktopError("no_accessibility", "Accessibility is off")


class _Obs:
    def __init__(self, exc=None):
        self.exc = exc

    def observe(self):
        if self.exc:
            raise self.exc
        return Observation(text="x", fingerprint="x")


class _Plan:
    def __init__(self, exc=None, action=None):
        self.exc = exc
        self.action = action or {"kind": "type_text", "text": "a"}

    def next_step(self, goal, observation, history):
        if self.exc:
            raise self.exc
        return {"action": self.action, "expect": {"text_contains": "a"}}


def _runner(observer, planner, executor=_Exec()):
    return TaskRunner(policy=SafetyPolicy(PolicyConfig(allowed_roots=[])), observer=observer, planner=planner,
                      executor=executor, verifier=_Verify(), confirmer=_Confirm(), max_failures=1)


def test_observer_failure_keeps_its_code():
    result = _runner(_Obs(DesktopError("no_accessibility", "off")), _Plan()).run("goal")
    assert result.status is TaskStatus.FAILED and result.code == "no_accessibility"


def test_model_error_is_reported_as_model_error():
    result = _runner(_Obs(), _Plan(exc=PlannerError("the model did not return JSON"))).run("goal")
    assert result.status is TaskStatus.FAILED and result.code == "model_error"


def test_repeated_execution_failure_keeps_the_app_code():
    result = _runner(_Obs(), _Plan()).run("goal")
    assert result.status is TaskStatus.FAILED and result.code == "no_accessibility"


def test_policy_refusal_and_budget_have_codes():
    refused = _runner(_Obs(), _Plan(action={"kind": "run_command", "command": ["rm", "-rf", "/"]})).run("goal")
    assert refused.status is TaskStatus.BLOCKED and refused.code == "policy_refused"


# ----- planner vision gate -----

class _FakeClient:
    def __init__(self, vision):
        self.vision = vision
        self.sent = None

    def supports_vision(self, model):
        return self.vision

    def chat_stream(self, model, messages, **kwargs):
        self.sent = messages
        yield '{"action": {"kind": "done", "summary": "ok"}, "expect": "ok"}'


def test_screenshot_is_attached_for_a_vision_model():
    client = _FakeClient(vision=True)
    planner = OllamaPlanner("llava", client=client)
    obs = Observation(text="Notes", fingerprint="f", image_png=PNG, captured_at=time.time())
    planner.next_step("goal", obs, [])
    user = client.sent[-1]
    assert user["images"] == [base64.b64encode(PNG).decode("ascii")]


def test_screenshot_for_a_text_model_is_refused_not_dropped():
    client = _FakeClient(vision=False)
    planner = OllamaPlanner("llama3", client=client)
    obs = Observation(text="Notes", fingerprint="f", image_png=PNG, captured_at=time.time())
    with pytest.raises(PlannerError):
        planner.next_step("goal", obs, [])
    assert client.sent is None


def test_text_only_message_has_no_images_field():
    client = _FakeClient(vision=False)
    OllamaPlanner("llama3", client=client).next_step("goal", Observation(text="Notes", fingerprint="f"), [])
    assert "images" not in client.sent[-1]
