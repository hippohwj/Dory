"""A fake LLM server for examples and tests (dory.FakeLLMServer).

It speaks the OpenAI Chat Completions API over HTTP, so the code under test
calls it with a real client (the openai SDK, LangChain's ChatOpenAI, ...)
exactly as it would call a model; only the base URL differs. The answers
come from a function the caller gives, the model's behaviour scripted, after
a latency drawn from a range, like a real model's: text, or a ChatReply
with tool calls. It can fail the next
requests with an HTTP error, such as 429 when a provider limits the rate,
and it keeps every request it received.

    POST /v1/chat/completions   a chat completion (not streamed)
    GET  /v1/models             the models it has been asked for

Standard library only; it runs in a thread of the calling process.
"""

from __future__ import annotations

import json
import random
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional, Union

_ERRORS = {
    429: ("rate_limit_error", "rate_limit_exceeded", "Rate limit reached for requests"),
    500: ("server_error", None, "The server had an error while processing your request"),
    503: ("server_error", None, "The engine is currently overloaded, please try again later"),
}


@dataclass(frozen=True)
class ChatRequest:
    """One chat completion request the server received."""

    model: str
    messages: tuple[dict[str, Any], ...]  # role and content, as sent
    body: dict[str, Any]  # the whole JSON body

    def last(self, role: str = "user") -> str:
        """The text of the last message with this role."""
        for message in reversed(self.messages):
            if message.get("role") == role:
                return _text(message.get("content"))
        raise LookupError(f"no {role} message")


@dataclass(frozen=True)
class ToolCallReply:
    """One tool call of a ChatReply; the server makes up an ID when none is given."""

    name: str
    arguments: Mapping[str, Any]
    id: Optional[str] = None


@dataclass(frozen=True)
class ChatReply:
    """An assistant reply that calls tools, possibly with text as well."""

    content: Optional[str] = None
    tool_calls: tuple[ToolCallReply, ...] = ()


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Clients that connect at the same moment wait in the listen queue. With
    # http.server's 5, some of a few dozen such connections are dropped and
    # their first requests end in connection errors.
    request_queue_size = 1024


class FakeLLMServer:
    """A local server that answers chat completions with respond(request).

    respond returns the assistant's reply as text, or a ChatReply with tool
    calls; an exception it raises becomes an HTTP 500. Each request waits a latency drawn uniformly from
    latency_seconds first. Use it as a context manager, or call start() and
    stop(); base_url is what a client takes as its base URL."""

    def __init__(
        self,
        respond: Callable[[ChatRequest], Union[str, ChatReply]],
        *,
        latency_seconds: tuple[float, float] = (0.5, 1.5),
        host: str = "127.0.0.1",
        port: int = 0,
        seed: Optional[int] = None,
    ) -> None:
        low, high = latency_seconds
        if not 0 <= low <= high:
            raise ValueError(f"latency_seconds must be 0 <= low <= high, not {latency_seconds}")
        self._respond = respond
        self._latency = (low, high)
        self._random = random.Random(seed)
        self._lock = threading.Lock()
        self._failures: list[int] = []
        self._requests: list[ChatRequest] = []
        self._server = _Server((host, port), _handler(self))
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    @property
    def requests(self) -> list[ChatRequest]:
        """The chat completion requests received so far, failed ones included."""
        with self._lock:
            return list(self._requests)

    def fail_next(self, count: int = 1, status: int = 429) -> None:
        """Answer the next count chat completion requests with this HTTP
        status and an OpenAI-style error body (429, 500 or 503)."""
        if status not in _ERRORS:
            raise ValueError(f"status must be one of {sorted(_ERRORS)}, not {status}")
        with self._lock:
            self._failures.extend([status] * count)

    def start(self) -> FakeLLMServer:
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._server.serve_forever, name="fake-llm-server", daemon=True
            )
            self._thread.start()
        return self

    def stop(self) -> None:
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join()
            self._thread = None
        self._server.server_close()

    def __enter__(self) -> FakeLLMServer:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # --- called by the request handler -------------------------------------------------

    def _complete(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        request = ChatRequest(
            model=str(body.get("model", "")),
            messages=tuple(body.get("messages") or ()),
            body=body,
        )
        with self._lock:
            self._requests.append(request)
            failure = self._failures.pop(0) if self._failures else None
            delay = self._random.uniform(*self._latency)
        time.sleep(delay)
        if failure is not None:
            return failure, _error(failure)
        try:
            reply = self._respond(request)
        except Exception as exc:
            return 500, _error(500, f"{type(exc).__name__}: {exc}")
        if not isinstance(reply, ChatReply):
            reply = ChatReply(content=reply)
        message: dict[str, Any] = {"role": "assistant", "content": reply.content, "refusal": None}
        calls = [
            {
                "id": call.id or f"call_{uuid.uuid4().hex[:24]}",
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(dict(call.arguments))},
            }
            for call in reply.tool_calls
        ]
        if calls:
            message["tool_calls"] = calls
        prompt = sum(len(_text(m.get("content"))) for m in request.messages) // 4 + 1
        written = len(reply.content or "") + sum(len(c["function"]["arguments"]) for c in calls)
        completion = written // 4 + 1
        return 200, {
            "id": f"chatcmpl-{uuid.uuid4().hex}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": request.model,
            "system_fingerprint": "fake",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "logprobs": None,
                    "finish_reason": "tool_calls" if calls else "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
            },
        }

    def _models(self) -> dict[str, Any]:
        with self._lock:
            names = sorted({r.model for r in self._requests if r.model})
        return {
            "object": "list",
            "data": [{"id": n, "object": "model", "created": 0, "owned_by": "fake"} for n in names],
        }


def _handler(server: FakeLLMServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        # The headers and the body go out in two writes; with Nagle's
        # algorithm the body waits for the client's delayed ACK of the
        # headers, about 40 ms on a kept-alive connection.
        disable_nagle_algorithm = True

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path.rstrip("/") != "/v1/chat/completions":
                self._send(404, {"error": {"message": f"unknown path {self.path}", "type": "invalid_request_error"}})
                return
            try:
                data = json.loads(body or b"{}")
            except ValueError:
                self._send(400, {"error": {"message": "the body is not JSON", "type": "invalid_request_error"}})
                return
            if data.get("stream"):
                self._send(400, {"error": {"message": "streaming is not supported", "type": "invalid_request_error"}})
                return
            self._send(*server._complete(data))

        def do_GET(self) -> None:
            if self.path.rstrip("/") == "/v1/models":
                self._send(200, server._models())
            else:
                self._send(404, {"error": {"message": f"unknown path {self.path}", "type": "invalid_request_error"}})

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            if status == 429:
                self.send_header("Retry-After", "1")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:
            pass  # keep the caller's output clean

    return Handler


def _error(status: int, message: Optional[str] = None) -> dict[str, Any]:
    kind, code, default = _ERRORS[status]
    return {"error": {"message": message or default, "type": kind, "param": None, "code": code}}


def _text(content: Any) -> str:
    """A message's content as text: a string, or the text parts of a list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return "" if content is None else str(content)
