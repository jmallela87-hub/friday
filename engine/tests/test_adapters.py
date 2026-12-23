"""Tests for friday_engine.adapters. Pure logic runs on any OS; the Quartz tap and
posting are macOS-only and are not exercised here."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

# Adapters need Pillow (requirements-adapters.txt). Without it this module is skipped, not failed.
pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from friday_engine.actions import ActionError, parse_action
from friday_engine.adapters.frames import ChangeGate, Frame, FrameRing, capture_frame_if_changed
from friday_engine.adapters.input_monitor import ESC_KEYCODE, UserInputMonitor
from friday_engine.adapters.killswitch import KillSwitch
from friday_engine.adapters.mac_quartz import NotSupported, OUR_TAG, open_app, parse_keys, plan_action
from friday_engine.adapters.ollama_planner import OllamaPlanner, PlannerError, is_loopback_url
from friday_engine.policy import PolicyConfig, SafetyPolicy, Verdict
from friday_engine.task import Observation, TaskRunner, TaskStatus


# ---------- kill switch ----------

def test_double_escape_within_window_triggers_stop():
    ks = KillSwitch(window_s=1.0)
    assert ks.on_escape(10.0) is False
    assert ks.stopped is False
    assert ks.on_escape(10.5) is True
    assert ks.stopped and ks.reason == "Esc pressed twice"


def test_escape_outside_window_does_not_trigger():
    ks = KillSwitch(window_s=1.0)
    ks.on_escape(10.0)
    assert ks.on_escape(12.0) is False
    assert not ks.stopped


# ---------- input monitor ----------

def test_agent_tagged_input_is_ignored():
    seen = []
    m = UserInputMonitor(KillSwitch(), on_user_input=seen.append)
    m.handle("mouse_down", None, tagged=True, now=1.0)
    assert seen == [] and m.user_events == 0 and m.last_user_input is None


def test_real_user_input_pauses_via_callback_and_records_idle_time():
    seen = []
    m = UserInputMonitor(KillSwitch(), on_user_input=seen.append)
    m.handle("key_down", 0, tagged=False, now=5.0)
    assert seen == ["key_down"]
    assert m.idle_for(now=7.0) == pytest.approx(2.0)


def test_idle_is_infinite_before_any_user_input():
    assert UserInputMonitor(KillSwitch()).idle_for(now=3.0) == float("inf")


def test_escape_twice_kills_and_does_not_count_as_user_input():
    killed = []
    m = UserInputMonitor(KillSwitch(), on_kill=lambda: killed.append(True))
    m.handle("key_down", ESC_KEYCODE, tagged=False, now=1.0)
    m.handle("key_down", ESC_KEYCODE, tagged=False, now=1.2)
    assert killed == [True]
    assert m.user_events == 1  # only the first Esc counted as input


def test_kill_switch_stops_a_running_task_through_the_runner():
    ks = KillSwitch()

    class Obs:
        def observe(self):
            ks.trigger("Esc pressed twice")  # the user hits Esc during the observe step
            return Observation("screen", "fp")

    class NeverPlanner:
        def next_step(self, *a):  # must not be reached
            raise AssertionError("planner ran after the kill switch fired")

    from friday_engine.adapters import killswitch as _  # noqa: F401  (import path check)
    from friday_engine.policy import PolicyConfig as PC
    runner = TaskRunner(policy=SafetyPolicy(PC(allowed_roots=[])), observer=Obs(), planner=NeverPlanner(),
                        executor=None, verifier=None, confirmer=None, killswitch=ks)
    result = runner.run("anything")
    assert result.status is TaskStatus.CANCELLED
    assert "Esc pressed twice" in result.reason


# ---------- frames ----------

def _img(value, size=(200, 120)):
    return Image.new("RGB", size, (value, value, value))


def test_identical_frame_is_skipped_until_heartbeat():
    gate = ChangeGate(threshold=1.5, heartbeat_s=2.0)
    assert gate.check(_img(10), 0.0)[0] is True          # first frame always kept
    assert gate.check(_img(10), 0.5) == (False, False, 0.0)
    assert gate.check(_img(10), 2.1)[0] is True          # heartbeat


def test_changed_frame_is_kept_and_marked_changed():
    gate = ChangeGate()
    gate.check(_img(10), 0.0)
    keep, changed, score = gate.check(_img(200), 0.1)
    assert keep and changed and score > 1.5


def test_ring_keeps_latest_and_reports_changes():
    ring = FrameRing(size=2)
    ring.push(Frame(t=1.0, changed=True, jpeg=b"a"))
    ring.push(Frame(t=2.0, changed=False, jpeg=b"b"))
    ring.push(Frame(t=3.0, changed=True, jpeg=b"c"))
    assert ring.newest().jpeg == b"c" and ring.newest().seq == 3
    assert ring.changed_after(2.5).t == 3.0
    assert ring.last_changed_t == 3.0


def test_capture_pipeline_produces_a_jpeg_frame():
    gate, ring = ChangeGate(), FrameRing()
    f = capture_frame_if_changed(gate, ring, _img(50, size=(2000, 1000)), now=1.0, max_edge=640)
    assert f is not None and f.jpeg[:2] == b"\xff\xd8"  # JPEG magic
    decoded = Image.open(__import__("io").BytesIO(f.jpeg))
    assert max(decoded.size) == 640


# ---------- macOS planning (pure) ----------

def test_key_combo_maps_to_keycode_and_flags():
    flags, main = parse_keys("cmd+shift+s")
    assert main == ["s"] and flags == 0x100000 | 0x20000
    strokes = plan_action(parse_action({"kind": "press_keys", "keys": "cmd+l"}))
    assert [s.down for s in strokes] == [True, False]
    assert strokes[0].keycode == 37 and strokes[0].flags == 0x100000


def test_option_alias_and_unknown_key_rejected():
    assert parse_keys("option+a")[0] == 0x80000
    with pytest.raises(ValueError):
        parse_keys("cmd+nonsense")
    with pytest.raises(ValueError):
        parse_keys("cmd+shift")  # no main key


def test_text_is_chunked_for_unicode_events():
    strokes = plan_action(parse_action({"kind": "type_text", "text": "x" * 45}))
    assert [len(s.text) for s in strokes] == [20, 20, 5]


def test_scroll_direction_sets_sign():
    up = plan_action(parse_action({"kind": "scroll", "direction": "up", "amount": 3}))[0]
    down = plan_action(parse_action({"kind": "scroll", "direction": "down", "amount": 3}))[0]
    assert up.dy == 3 and down.dy == -3


def test_element_click_is_refused_not_simulated():
    with pytest.raises(NotSupported):
        plan_action(parse_action({"kind": "click_element", "target": "12"}))


def test_open_app_refuses_names_outside_the_allowed_list():
    with pytest.raises(PermissionError):
        open_app("Calculator", {"Safari"})


def test_our_tag_is_the_documented_marker():
    assert OUR_TAG == 0x05C7D1FE


# ---------- Ollama planner (real loopback HTTP server) ----------

def _serve(reply_content, status=200, raw=None):
    """Starts a loopback server that speaks Ollama's /api/chat. Returns (server, url)."""
    captured = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            captured["body"] = json.loads(self.rfile.read(length))
            if raw is not None:
                payload = raw
            elif captured["body"].get("stream"):  # Ollama streams NDJSON, final line has done:true
                payload = (json.dumps({"message": {"role": "assistant", "content": reply_content}, "done": False})
                           + "\n" + json.dumps({"message": {"role": "assistant", "content": ""}, "done": True})
                           + "\n").encode()
            else:
                payload = json.dumps({"message": {"content": reply_content}}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/x-ndjson" if captured["body"].get("stream") else "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.captured = captured
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_loopback_addresses_only():
    assert is_loopback_url("http://127.0.0.1:11434")
    assert is_loopback_url("http://localhost:11434")
    assert is_loopback_url("http://[::1]:11434")
    assert not is_loopback_url("http://192.168.1.5:11434")
    assert not is_loopback_url("https://api.example.com")
    with pytest.raises(PlannerError):
        OllamaPlanner("qwen", base_url="http://10.0.0.2:11434")


def test_planner_round_trip_returns_a_valid_action():
    reply = json.dumps({"action": {"kind": "press_keys", "keys": "cmd+l"}, "expect": "address bar focused"})
    srv, url = _serve(reply)
    try:
        planner = OllamaPlanner("test-model", base_url=url)
        raw = planner.next_step("open the address bar", Observation("Safari window", "fp"), ["none yet"])
        action = parse_action(raw["action"])
        assert action.kind.value == "press_keys"
        sent = srv.captured["body"]
        assert sent["model"] == "test-model" and sent["stream"] is True and sent["format"] == "json"
        assert "open the address bar" in sent["messages"][1]["content"]
    finally:
        srv.shutdown()


def test_planner_rejects_prose_instead_of_json():
    srv, url = _serve("I think you should click the button.")
    try:
        with pytest.raises(PlannerError, match="did not return JSON"):
            OllamaPlanner("m", base_url=url).next_step("g", Observation("s", "f"), [])
    finally:
        srv.shutdown()


def test_planner_rejects_reply_without_action_object():
    srv, url = _serve(json.dumps({"click": "here"}))
    try:
        with pytest.raises(PlannerError, match="no action object"):
            OllamaPlanner("m", base_url=url).next_step("g", Observation("s", "f"), [])
    finally:
        srv.shutdown()


def test_unreachable_ollama_is_a_planner_error_not_a_guess():
    planner = OllamaPlanner("m", base_url="http://127.0.0.1:9", timeout=2)  # port 9: nothing listens
    with pytest.raises(PlannerError, match="not reachable"):
        planner.next_step("g", Observation("s", "f"), [])


def test_model_output_with_a_forbidden_action_is_rejected_by_the_schema():
    reply = json.dumps({"action": {"kind": "run_command", "command": ["rm", "-rf", "/"], "extra": 1}})
    srv, url = _serve(reply)
    try:
        raw = OllamaPlanner("m", base_url=url).next_step("g", Observation("s", "f"), [])
        with pytest.raises(ActionError):
            parse_action(raw["action"])
    finally:
        srv.shutdown()


def test_planner_plus_runner_plus_policy_refuses_unlisted_command():
    """End to end through the real runner: the model proposes a command outside the allowlist,
    the policy denies it, and the executor never runs."""
    reply = json.dumps({"action": {"kind": "run_command", "command": ["rm", "-rf", "/tmp/x"]}})
    srv, url = _serve(reply)
    ran = []

    class Exec:
        def execute(self, action):
            ran.append(action)

    class Obs:
        def observe(self):
            return Observation("desktop", "fp")

    class NoVerify:
        def check(self, *a):
            return True

    class NoConfirm:
        def confirm(self, *a):
            return False

    try:
        runner = TaskRunner(
            policy=SafetyPolicy(PolicyConfig(allowed_roots=[])),
            observer=Obs(), planner=OllamaPlanner("m", base_url=url), executor=Exec(),
            verifier=NoVerify(), confirmer=NoConfirm(), max_failures=1,
        )
        result = runner.run("delete things")
        assert ran == []
        assert result.status in (TaskStatus.FAILED, TaskStatus.BLOCKED, TaskStatus.STOPPED)
        assert SafetyPolicy(PolicyConfig(allowed_roots=[])).evaluate(
            parse_action({"kind": "run_command", "command": ["rm", "-rf", "/tmp/x"]})).verdict is Verdict.DENY
    finally:
        srv.shutdown()


def test_kill_switch_during_planning_blocks_execution():
    ks = KillSwitch()
    ran = []

    class Obs:
        def observe(self):
            return Observation("desktop", "fp")

    class Planner:
        def next_step(self, *a):
            ks.trigger("Esc pressed twice")  # user presses Esc while the model is thinking
            return {"action": {"kind": "type_text", "text": "should never be typed"}, "expect": {"x": 1}}

    class Exec:
        def execute(self, action):
            ran.append(action)

    class Verify:
        def check(self, *a):
            return True

    runner = TaskRunner(policy=SafetyPolicy(PolicyConfig(allowed_roots=[])), observer=Obs(), planner=Planner(),
                        executor=Exec(), verifier=Verify(), confirmer=None, killswitch=ks)
    result = runner.run("type something")
    assert ran == []
    assert result.status is TaskStatus.CANCELLED
