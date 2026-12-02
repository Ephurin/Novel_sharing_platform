"""
OpenAI-compatible stub LLM for robustness tests. Modes (switchable at runtime): ok, 503, hang, off.
- ok:   GET /models -> one model; POST /chat/completions -> a short Vietnamese suggestion.
- 503:  every request answers 503.
- hang: requests sleep `hang_seconds` before answering (exceeds the callers' timeouts).
- off:  the listening socket is closed (connection refused).
Only binds 127.0.0.1 on a port chosen by the caller.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional


class StubLLM:
    def __init__(self, port: int, hang_seconds: float = 40.0):
        self.port = port
        self.mode = "ok"
        self.hang_seconds = hang_seconds
        self.calls = 0
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self) -> None:
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):  # quiet
                return

            def _answer(self, payload: dict, status: int = 200) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
                    pass  # the caller already gave up (hang mode): expected

            def _common(self) -> bool:
                stub.calls += 1
                if stub.mode == "503":
                    self._answer({"error": {"message": "stub unavailable", "type": "server_error"}}, 503)
                    return False
                if stub.mode == "hang":
                    time.sleep(stub.hang_seconds)
                    self._answer({"error": {"message": "stub hung"}}, 504)
                    return False
                return True

            def do_GET(self):  # noqa: N802
                if self._common():
                    self._answer({"object": "list", "data": [{"id": "stub-model", "object": "model"}]})

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                if self._common():
                    self._answer({"id": "stub-1", "object": "chat.completion", "model": "stub-model",
                                  "choices": [{"index": 0, "finish_reason": "stop",
                                               "message": {"role": "assistant", "content": "Gợi ý thử nghiệm: Kael dừng lại trước cổng thành, nhớ lời thề với Elara."}}],
                                  "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}})

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def set_mode(self, mode: str) -> None:
        if mode == "off":
            self.stop()
        elif self.server is None:
            self.start()
        self.mode = mode

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
