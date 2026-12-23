"""Local Ollama client: discovery, capability checks, memory control and cancellable streaming.

Standard library only. Endpoint paths used: /api/version, /api/tags, /api/ps, /api/show,
/api/generate (used only to unload a model with keep_alive 0), /api/chat.
Those paths are the documented Ollama HTTP API as I know it; they have NOT been checked against
a running Ollama in this build. Tests use a stub server that speaks the same paths.

Rules enforced here:
- Only loopback endpoints (127.0.0.1, localhost, ::1). No cloud endpoints, ever.
- A reply that is not the expected JSON raises OllamaError. Nothing is guessed.
- Vision is reported only when Ollama lists the "vision" capability for the model.
"""

from __future__ import annotations

import ipaddress
import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Sequence
from urllib.parse import urlsplit

GB = 1024 ** 3


class OllamaError(RuntimeError):
    code = "model_error"
    """A user-safe description of an Ollama failure."""


class Cancelled(OllamaError):
    """The caller cancelled the request."""


def is_loopback_url(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class CancelToken:
    """Cancels a blocking request from another thread by closing its socket."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._closers: list[Callable[[], None]] = []
        self._lock = threading.Lock()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def attach(self, closer: Callable[[], None]) -> None:
        with self._lock:
            if self._event.is_set():
                closer()
                return
            self._closers.append(closer)

    def cancel(self) -> None:
        with self._lock:
            self._event.set()
            closers, self._closers = self._closers, []
        for close in closers:
            try:
                close()
            except Exception:
                pass


@dataclass(frozen=True)
class InstalledModel:
    name: str
    size_bytes: int
    family: str = ""
    parameter_size: str = ""
    quantization: str = ""


@dataclass
class ChatOptions:
    temperature: float = 0.0
    num_ctx: int = 4096          # moderate context on a 16 GB machine
    num_predict: int = 1024      # hard cap on output tokens
    keep_alive: str = "5m"


class OllamaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout: float = 10.0,
                 stall_timeout: float = 60.0) -> None:
        if not is_loopback_url(base_url):
            raise OllamaError("the Ollama address must be on this Mac (loopback)")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout              # connect and short calls
        self.stall_timeout = stall_timeout  # max silence between streamed lines

    # ---------- transport ----------

    def _call(self, path: str, body: dict | None = None, timeout: float | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base_url + path, data=data,
                                     headers={"Content-Type": "application/json"},
                                     method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise OllamaError(_http_error_text(exc)) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise OllamaError("Ollama is not reachable on this Mac") from None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise OllamaError("Ollama returned a response that is not JSON") from None

    # ---------- discovery and status ----------

    def version(self) -> str:
        body = self._call("/api/version")
        if not isinstance(body, dict) or not isinstance(body.get("version"), str):
            raise OllamaError("Ollama returned an unexpected version response")
        return body["version"]

    def list_models(self) -> list[InstalledModel]:
        body = self._call("/api/tags")
        items = body.get("models") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise OllamaError("Ollama returned an unexpected model list")
        out = []
        for m in items:
            if not isinstance(m, dict) or not isinstance(m.get("name"), str):
                continue
            details = m.get("details") if isinstance(m.get("details"), dict) else {}
            out.append(InstalledModel(
                name=m["name"],
                size_bytes=int(m.get("size") or 0),
                family=str(details.get("family", "")),
                parameter_size=str(details.get("parameter_size", "")),
                quantization=str(details.get("quantization_level", "")),
            ))
        return out

    def capabilities(self, model: str) -> set[str]:
        body = self._call("/api/show", {"model": model})
        caps = body.get("capabilities") if isinstance(body, dict) else None
        if not isinstance(caps, list):
            return set()  # unknown means not claimed
        return {str(c) for c in caps}

    def supports_vision(self, model: str) -> bool:
        return "vision" in self.capabilities(model)

    def loaded_models(self) -> list[str]:
        body = self._call("/api/ps")
        items = body.get("models") if isinstance(body, dict) else None
        if not isinstance(items, list):
            raise OllamaError("Ollama returned an unexpected running-model response")
        return [m["name"] for m in items if isinstance(m, dict) and isinstance(m.get("name"), str)]

    # ---------- memory ----------

    def unload(self, model: str) -> None:
        """Ask Ollama to drop a model from memory now (keep_alive 0)."""
        self._call("/api/generate", {"model": model, "keep_alive": 0}, timeout=self.timeout)

    def switch_to(self, model: str) -> list[str]:
        """Unload every running model except `model`. Returns the names that were unloaded."""
        unloaded = []
        for name in self.loaded_models():
            if name != model:
                self.unload(name)
                unloaded.append(name)
        return unloaded

    # ---------- streaming chat ----------

    def chat_stream(self, model: str, messages: Sequence[dict], *, options: ChatOptions | None = None,
                    json_format: bool = False, cancel: CancelToken | None = None) -> Iterator[str]:
        """Yield content fragments as they arrive. Raises Cancelled, or OllamaError on any fault."""
        opts = options or ChatOptions()
        body: dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "stream": True,
            "keep_alive": opts.keep_alive,
            "options": {"temperature": opts.temperature, "num_ctx": opts.num_ctx,
                        "num_predict": opts.num_predict},
        }
        if json_format:
            body["format"] = "json"
        if cancel is not None and cancel.cancelled:
            raise Cancelled("cancelled before the request started")
        req = urllib.request.Request(self.base_url + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            raise OllamaError(_http_error_text(exc)) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            if cancel is not None and cancel.cancelled:
                raise Cancelled("cancelled") from None
            raise OllamaError("Ollama is not reachable on this Mac") from None

        # Per-read timeout: a stalled stream fails after stall_timeout seconds of silence.
        try:
            resp.fp.raw._sock.settimeout(self.stall_timeout)  # type: ignore[attr-defined]
        except Exception:
            pass
        if cancel is not None:
            cancel.attach(resp.close)
        done = False
        try:
            for raw_line in resp:
                if cancel is not None and cancel.cancelled:
                    raise Cancelled("cancelled")
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    raise OllamaError("Ollama sent a malformed stream line") from None
                if not isinstance(chunk, dict):
                    raise OllamaError("Ollama sent a malformed stream line")
                if "error" in chunk:
                    raise OllamaError(f"Ollama reported an error: {str(chunk['error'])[:200]}")
                message = chunk.get("message")
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    if message["content"]:
                        yield message["content"]
                if chunk.get("done") is True:
                    done = True
                    break
        except Cancelled:
            raise
        except (OSError, TimeoutError, ValueError) as exc:
            if cancel is not None and cancel.cancelled:
                raise Cancelled("cancelled") from None
            raise OllamaError(f"the model stopped responding ({type(exc).__name__})") from None
        finally:
            resp.close()
        if not done:
            if cancel is not None and cancel.cancelled:
                raise Cancelled("cancelled")
            raise OllamaError("the model stream ended before it finished")


def _http_error_text(exc: urllib.error.HTTPError) -> str:
    try:
        body = json.loads(exc.read().decode("utf-8"))
        detail = body.get("error") if isinstance(body, dict) else None
    except Exception:
        detail = None
    if exc.code == 404:
        return f"Ollama does not have that model installed{': ' + detail if detail else ''}"
    return f"Ollama returned HTTP {exc.code}{': ' + str(detail)[:200] if detail else ''}"


# ---------- model selection (no hard-coded tags) ----------

def choose_model(models: Sequence[InstalledModel], preferred: str | None = None,
                 memory_budget_bytes: int = 10 * GB) -> InstalledModel | None:
    """A chosen model must be installed. Never silently substitute another one.

    With no preference: the largest installed model that fits the budget. This is a heuristic,
    not a quality measure. Larger models usually fit less and run slower on 16 GB.
    """
    if preferred:
        for m in models:
            if m.name == preferred:
                return m
        return None
    fitting = [m for m in models if 0 < m.size_bytes <= memory_budget_bytes]
    return max(fitting, key=lambda m: m.size_bytes) if fitting else None
