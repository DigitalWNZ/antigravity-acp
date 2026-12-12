#!/usr/bin/env python3
"""Simulated Enterprise Model Gateway supporting both GenAI and OpenAI wire protocols.

Records every incoming request (method, path, headers, JSON body) so tests or
interactive demos can verify Authorization, custom headers, and Antigravity
enterprise billing attribution headers (User-Agent, X-Goog-Api-Client).
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any


class GatewayRecorder:
  """Thread-safe log of incoming requests seen by the simulated gateway."""

  def __init__(self) -> None:
    self._lock = threading.Lock()
    self.requests: list[dict[str, Any]] = []

  def add(self, entry: dict[str, Any]) -> None:
    with self._lock:
      self.requests.append(entry)

  def snapshot(self) -> list[dict[str, Any]]:
    with self._lock:
      return list(self.requests)


def make_handler(
    recorder: GatewayRecorder,
    *,
    required_bearer: str | None = None,
    reply_prefix: str = "Simulated Enterprise Gateway OK",
    verbose: bool = False,
) -> type[BaseHTTPRequestHandler]:
  class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
      if verbose:
        print(f"[mock-gateway] {fmt % args}", flush=True)

    def _read_body(self) -> bytes:
      length = int(self.headers.get("Content-Length", "0") or "0")
      return self.rfile.read(length) if length > 0 else b""

    def _record(self, raw_body: bytes) -> dict[str, Any]:
      headers = {k: v for k, v in self.headers.items()}
      parsed: Any = None
      if raw_body:
        try:
          parsed = json.loads(raw_body.decode("utf-8"))
        except ValueError:
          parsed = raw_body.decode("utf-8", errors="replace")
      entry = {
          "ts": time.time(),
          "method": self.command,
          "path": self.path,
          "headers": headers,
          "body": parsed,
      }
      recorder.add(entry)
      if verbose:
        print(
            f"[mock-gateway] {self.command} {self.path} | "
            f"Auth={headers.get('Authorization', '<missing>')} | "
            f"UA={headers.get('User-Agent', '<missing>')}",
            flush=True,
        )
      return entry

    def _check_auth(self, headers: dict[str, str]) -> bool:
      if not required_bearer:
        return True
      got = headers.get("Authorization", "")
      if got != f"Bearer {required_bearer}":
        payload = json.dumps({
            "error": {
                "code": 401,
                "message": f"Invalid gateway bearer token (got {got!r})",
            }
        }).encode("utf-8")
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        return False
      return True

    def _send_json(self, obj: Any, status: int = 200) -> None:
      data = json.dumps(obj).encode("utf-8")
      self.send_response(status)
      self.send_header("Content-Type", "application/json")
      self.send_header("Content-Length", str(len(data)))
      self.end_headers()
      self.wfile.write(data)

    def _send_sse(self, events: list[str]) -> None:
      body = "".join(f"data: {ev}\n\n" for ev in events).encode("utf-8")
      self.send_response(200)
      self.send_header("Content-Type", "text/event-stream")
      self.send_header("Cache-Control", "no-cache")
      self.send_header("Content-Length", str(len(body)))
      self.end_headers()
      self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
      entry = self._record(b"")
      if not self._check_auth(entry["headers"]):
        return
      if "/v1beta/models" in self.path:
        self._send_json({
            "models": [
                {
                    "name": "models/gemini-3.8-flash",
                    "displayName": "Gemini 3.8 Flash (Gateway)",
                    "inputTokenLimit": 1048576,
                    "outputTokenLimit": 65536,
                    "supportedGenerationMethods": ["generateContent", "streamGenerateContent"],
                },
                {
                    "name": "models/gemini-3.1-pro-preview",
                    "displayName": "Gemini 3.1 Pro (Gateway)",
                    "inputTokenLimit": 1048576,
                    "outputTokenLimit": 65536,
                    "supportedGenerationMethods": ["generateContent", "streamGenerateContent"],
                },
            ]
        })
        return
      if "/v1/models" in self.path or self.path.rstrip("/").endswith("/models"):
        self._send_json({
            "object": "list",
            "data": [
                {"id": "custom-gemini-4-pro", "object": "model", "owned_by": "enterprise-gateway"},
                {"id": "gemini-3.8-flash", "object": "model", "owned_by": "enterprise-gateway"},
            ],
        })
        return
      self._send_json({"status": "ok", "gateway": "simulated-enterprise-gateway"})

    def do_POST(self) -> None:  # noqa: N802
      raw = self._read_body()
      entry = self._record(raw)
      if not self._check_auth(entry["headers"]):
        return

      hdrs = entry["headers"]
      cost_center = hdrs.get("X-Cost-Center") or hdrs.get("x-cost-center") or "(unset)"
      sso_email = hdrs.get("Sso-Email") or hdrs.get("sso-email") or "(unset)"
      reply_text = (
          f"{reply_prefix}! Routed via {self.path} | "
          f"X-Cost-Center={cost_center} | Sso-Email={sso_email}"
      )

      # OpenAI Chat Completions wire protocol
      if "/chat/completions" in self.path:
        req_body = entry["body"] if isinstance(entry["body"], dict) else {}
        model = req_body.get("model", "custom-gemini-4-pro")
        if req_body.get("stream"):
          chunk1 = json.dumps({
              "id": "chatcmpl-gw-demo-1",
              "object": "chat.completion.chunk",
              "created": int(time.time()),
              "model": model,
              "choices": [{
                  "index": 0,
                  "delta": {"role": "assistant", "content": reply_text},
                  "finish_reason": None,
              }],
          })
          chunk2 = json.dumps({
              "id": "chatcmpl-gw-demo-1",
              "object": "chat.completion.chunk",
              "created": int(time.time()),
              "model": model,
              "choices": [{
                  "index": 0,
                  "delta": {},
                  "finish_reason": "stop",
              }],
              "usage": {
                  "prompt_tokens": 12,
                  "completion_tokens": 18,
                  "total_tokens": 30,
              },
          })
          self._send_sse([chunk1, chunk2, "[DONE]"])
        else:
          self._send_json({
              "id": "chatcmpl-gw-demo-1",
              "object": "chat.completion",
              "created": int(time.time()),
              "model": model,
              "choices": [{
                  "index": 0,
                  "message": {"role": "assistant", "content": reply_text},
                  "finish_reason": "stop",
              }],
              "usage": {
                  "prompt_tokens": 12,
                  "completion_tokens": 18,
                  "total_tokens": 30,
              },
          })
        return

      # GenAI / Gemini wire protocol
      genai_resp = {
          "candidates": [{
              "content": {
                  "role": "model",
                  "parts": [{"text": reply_text}],
              },
              "finishReason": "STOP",
              "index": 0,
          }],
          "usageMetadata": {
              "promptTokenCount": 14,
              "candidatesTokenCount": 20,
              "totalTokenCount": 34,
          },
      }
      if "alt=sse" in self.path or "streamGenerateContent" in self.path:
        self._send_sse([json.dumps(genai_resp)])
      else:
        self._send_json(genai_resp)

  return Handler


class SimulatedEnterpriseGateway:
  """Context manager hosting the mock gateway on an ephemeral localhost port."""

  def __init__(
      self,
      *,
      port: int = 0,
      required_bearer: str | None = None,
      reply_prefix: str = "Simulated Enterprise Gateway OK",
      verbose: bool = False,
  ) -> None:
    self.recorder = GatewayRecorder()
    handler_cls = make_handler(
        self.recorder,
        required_bearer=required_bearer,
        reply_prefix=reply_prefix,
        verbose=verbose,
    )
    self._server = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    self.port = self._server.server_address[1]
    self.base_url = f"http://127.0.0.1:{self.port}"
    self._thread = threading.Thread(
        target=self._server.serve_forever, daemon=True
    )

  def start(self) -> "SimulatedEnterpriseGateway":
    self._thread.start()
    return self

  def stop(self) -> None:
    self._server.shutdown()
    self._server.server_close()

  def __enter__(self) -> "SimulatedEnterpriseGateway":
    return self.start()

  def __exit__(self, *_: Any) -> None:
    self.stop()


def main() -> None:
  parser = argparse.ArgumentParser(
      description="Run a standalone simulated Enterprise Model Gateway."
  )
  parser.add_argument("--port", type=int, default=18080)
  parser.add_argument("--bearer", default="demo-enterprise-gateway-token")
  args = parser.parse_args()
  gw = SimulatedEnterpriseGateway(
      port=args.port, required_bearer=args.bearer, verbose=True
  )
  print(f"Simulated Enterprise Gateway listening on {gw.base_url}", flush=True)
  print(f"Expected Authorization: Bearer {args.bearer}", flush=True)
  print("Supports both GenAI (/v1beta/models/...) and OpenAI (/v1/chat/completions).", flush=True)
  try:
    gw._server.serve_forever()
  except KeyboardInterrupt:
    gw.stop()


if __name__ == "__main__":
  main()
