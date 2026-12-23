"""OllamaClient against a stub server that speaks the documented Ollama paths.

The stub is NOT Ollama. Real Ollama is not available in this build, so these tests prove the
client's handling of the protocol, cancellation and failures, not model behaviour."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from friday_engine.llm.ollama import (
    GB, CancelToken, Cancelled, ChatOptions, InstalledModel, OllamaClient, OllamaError,
    choose_model, is_loopback_url,
)


class Stub:
    def __init__(self):
        self.models = [
            {"name": "qwen-a:7b", "size": 5 * GB, "details": {"family": "qwen2", "parameter_size": "7B",
                                                              "quantization_level": "Q4_K_M"}},
            {"name": "big:30b", "size": 20 * GB, "details": {}},
            {"name": "small:1b", "size": 1 * GB, "details": {}},
        ]
        self.loaded = ["qwen-a:7b", "small:1b"]
        self.caps = {"qwen-a:7b": ["completion", "vision"], "small:1b": ["completion"]}
        self.unloaded = []
        self.chat_lines = None       # list of (delay_s, dict) for streaming replies
        self.chat_status = 200
        self.chat_raw = None         # raw bytes returned instead of streaming
        self.seen_chat = None


def _make_handler(stub):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, body: bytes, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/version":
                self._send(200, json.dumps({"version": "0.test"}).encode())
            elif self.path == "/api/tags":
                self._send(200, json.dumps({"models": stub.models}).encode())
            elif self.path == "/api/ps":
                self._send(200, json.dumps({"models": [{"name": n} for n in stub.loaded]}).encode())
            else:
                self._send(404, b'{"error":"not found"}')

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/show":
                self._send(200, json.dumps({"capabilities": stub.caps.get(body["model"], [])}).encode())
            elif self.path == "/api/generate":
                stub.unloaded.append(body["model"])
                stub.loaded = [m for m in stub.loaded if m != body["model"]]
                self._send(200, b'{"done":true}')
            elif self.path == "/api/chat":
                stub.seen_chat = body
                if stub.chat_status != 200:
                    self._send(stub.chat_status, b'{"error":"model \'x\' not found"}')
                    return
                if stub.chat_raw is not None:
                    self._send(200, stub.chat_raw, "application/x-ndjson")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                try:
                    for delay, line in stub.chat_lines or []:
                        time.sleep(delay)
                        self.wfile.write((json.dumps(line) + "\n").encode())
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
            else:
                self._send(404, b'{"error":"not found"}')

    return H


@pytest.fixture
def server():
    stub = Stub()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(stub))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    stub.url = f"http://127.0.0.1:{srv.server_address[1]}"
    yield stub
    srv.shutdown()
    srv.server_close()


def _chunks(text, done_line=True):
    lines = [(0, {"message": {"content": text}, "done": False})]
    if done_line:
        lines.append((0, {"message": {"content": ""}, "done": True}))
    return lines


# ---------- endpoint rules ----------

def test_only_loopback_endpoints_are_accepted():
    assert not is_loopback_url("https://api.openai.com")
    with pytest.raises(OllamaError):
        OllamaClient("http://203.0.113.5:11434")


# ---------- discovery ----------

def test_version_and_installed_models(server):
    c = OllamaClient(server.url)
    assert c.version() == "0.test"
    models = c.list_models()
    assert [m.name for m in models] == ["qwen-a:7b", "big:30b", "small:1b"]
    assert models[0].family == "qwen2" and models[0].quantization == "Q4_K_M"


def test_vision_only_when_ollama_claims_it(server):
    c = OllamaClient(server.url)
    assert c.supports_vision("qwen-a:7b") is True
    assert c.supports_vision("small:1b") is False
    assert c.supports_vision("big:30b") is False  # no capabilities listed: not claimed


def test_loaded_models_and_switching_unloads_others(server):
    c = OllamaClient(server.url)
    assert c.loaded_models() == ["qwen-a:7b", "small:1b"]
    unloaded = c.switch_to("qwen-a:7b")
    assert unloaded == ["small:1b"]
    assert server.unloaded == ["small:1b"]
    assert c.loaded_models() == ["qwen-a:7b"]


def test_unreachable_server_is_a_clear_error():
    c = OllamaClient("http://127.0.0.1:9", timeout=1)
    with pytest.raises(OllamaError, match="not reachable"):
        c.version()


def test_non_json_discovery_reply_is_rejected(server):
    server.models = None  # tags returns {"models": null}
    with pytest.raises(OllamaError, match="unexpected model list"):
        OllamaClient(server.url).list_models()


# ---------- model choice ----------

def test_no_model_is_chosen_silently_when_preference_is_missing(server):
    models = OllamaClient(server.url).list_models()
    assert choose_model(models, preferred="not-installed") is None


def test_default_choice_is_largest_model_within_budget(server):
    models = OllamaClient(server.url).list_models()
    assert choose_model(models).name == "qwen-a:7b"  # 20 GB model is over the 10 GB budget
    assert choose_model([InstalledModel("huge", 40 * GB)]) is None


# ---------- streaming ----------

def test_streaming_yields_fragments_in_order(server):
    server.chat_lines = [(0, {"message": {"content": "he"}, "done": False}),
                         (0, {"message": {"content": "llo"}, "done": False}),
                         (0, {"message": {"content": ""}, "done": True})]
    out = list(OllamaClient(server.url).chat_stream("m", [{"role": "user", "content": "hi"}],
                                                    options=ChatOptions(num_ctx=2048), json_format=True))
    assert "".join(out) == "hello"
    assert server.seen_chat["format"] == "json" and server.seen_chat["options"]["num_ctx"] == 2048


def test_http_404_names_the_missing_model(server):
    server.chat_status = 404
    with pytest.raises(OllamaError, match="does not have that model installed"):
        list(OllamaClient(server.url).chat_stream("x", [{"role": "user", "content": "hi"}]))


def test_malformed_stream_line_is_an_error(server):
    server.chat_raw = b'{"message":{"content":"ok"},"done":false}\nthis is not json\n'
    with pytest.raises(OllamaError, match="malformed stream line"):
        list(OllamaClient(server.url).chat_stream("m", [{"role": "user", "content": "hi"}]))


def test_stream_that_ends_without_done_is_an_error(server):
    server.chat_raw = b'{"message":{"content":"partial"},"done":false}\n'
    with pytest.raises(OllamaError, match="ended before it finished"):
        list(OllamaClient(server.url).chat_stream("m", [{"role": "user", "content": "hi"}]))


def test_error_object_inside_stream_is_reported(server):
    server.chat_raw = b'{"error":"out of memory"}\n'
    with pytest.raises(OllamaError, match="out of memory"):
        list(OllamaClient(server.url).chat_stream("m", [{"role": "user", "content": "hi"}]))


def test_cancel_during_a_slow_stream_stops_it_promptly(server):
    # The server sends a line every 0.4 s for 25 lines (about 10 s in total).
    server.chat_lines = [(0.4, {"message": {"content": "x"}, "done": False}) for _ in range(25)]
    server.chat_lines.append((0, {"message": {"content": ""}, "done": True}))
    token = CancelToken()
    client = OllamaClient(server.url, timeout=5, stall_timeout=5)
    got = []

    def consume():
        try:
            for frag in client.chat_stream("m", [{"role": "user", "content": "hi"}], cancel=token):
                got.append(frag)
        except Cancelled:
            got.append("<cancelled>")

    t = threading.Thread(target=consume)
    started = time.monotonic()
    t.start()
    time.sleep(0.9)
    token.cancel()
    t.join(timeout=3)
    elapsed = time.monotonic() - started
    assert not t.is_alive(), "consumer kept running after cancel"
    assert got[-1] == "<cancelled>"
    assert elapsed < 4.0, f"cancel took {elapsed:.1f}s"


def test_cancel_before_request_raises_without_contacting_ollama(server):
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        list(OllamaClient(server.url).chat_stream("m", [{"role": "user", "content": "hi"}], cancel=token))
    assert server.seen_chat is None


def test_stalled_stream_times_out(server):
    # One line, then silence longer than the stall timeout.
    server.chat_lines = [(0, {"message": {"content": "a"}, "done": False}), (3.0, {"done": True})]
    client = OllamaClient(server.url, timeout=1, stall_timeout=0.5)
    with pytest.raises(OllamaError, match="stopped responding"):
        list(client.chat_stream("m", [{"role": "user", "content": "hi"}]))
