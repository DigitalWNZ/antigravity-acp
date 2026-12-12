"""Minimal JSON-RPC 2.0 over stdio client for testing antigravity acp."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from typing import Any


class ACPClient:
  """Drives an ACP server subprocess over line-delimited JSON-RPC 2.0."""

  def __init__(
      self,
      cmd: list[str],
      *,
      cwd: str,
      env: dict[str, str] | None = None,
      stderr_log: str | None = None,
  ) -> None:
    self._cmd = cmd
    self._cwd = cwd
    self._env = env
    self._stderr_log = stderr_log
    self._stderr_fh = None
    self._proc: subprocess.Popen[str] | None = None
    self._next_id = 1
    self._pending: dict[int, queue.Queue[dict[str, Any]]] = {}
    self._pending_lock = threading.Lock()
    self.notifications: list[dict[str, Any]] = []
    self._reader_thread: threading.Thread | None = None

  def start(self) -> None:
    stderr_target: Any = subprocess.PIPE
    if self._stderr_log:
      os.makedirs(os.path.dirname(self._stderr_log), exist_ok=True)
      self._stderr_fh = open(self._stderr_log, "w", encoding="utf-8")
      stderr_target = self._stderr_fh
    self._proc = subprocess.Popen(
        self._cmd,
        cwd=self._cwd,
        env=self._env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr_target,
        text=True,
        bufsize=1,
    )
    self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
    self._reader_thread.start()

  def _read_loop(self) -> None:
    assert self._proc is not None and self._proc.stdout is not None
    for raw_line in self._proc.stdout:
      line = raw_line.strip()
      if not line:
        continue
      try:
        msg = json.loads(line)
      except json.JSONDecodeError:
        continue
      # Respond automatically to any server->client permission requests if needed.
      if "id" in msg and "method" in msg:
        self._handle_server_request(msg)
        continue
      if "id" in msg and ("result" in msg or "error" in msg):
        req_id = msg["id"]
        with self._pending_lock:
          q = self._pending.pop(req_id, None)
        if q is not None:
          q.put(msg)
      else:
        self.notifications.append(msg)

  def _handle_server_request(self, msg: dict[str, Any]) -> None:
    method = msg.get("method", "")
    req_id = msg["id"]
    if method == "session/request_permission":
      options = msg.get("params", {}).get("options", [])
      chosen = options[0]["optionId"] if options else "allow_once"
      self._write({
          "jsonrpc": "2.0",
          "id": req_id,
          "result": {"outcome": {"outcome": "selected", "optionId": chosen}},
      })
    else:
      self._write({
          "jsonrpc": "2.0",
          "id": req_id,
          "error": {"code": -32601, "message": f"Unsupported client method {method}"},
      })

  def _write(self, payload: dict[str, Any]) -> None:
    assert self._proc is not None and self._proc.stdin is not None
    self._proc.stdin.write(json.dumps(payload) + "\n")
    self._proc.stdin.flush()

  def send_request_async(
      self, method: str, params: dict[str, Any] | None = None
  ) -> tuple[int, queue.Queue[dict[str, Any]]]:
    with self._pending_lock:
      req_id = self._next_id
      self._next_id += 1
      q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
      self._pending[req_id] = q
    payload: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": method,
    }
    if params is not None:
      payload["params"] = params
    self._write(payload)
    return req_id, q

  def call(
      self,
      method: str,
      params: dict[str, Any] | None = None,
      *,
      timeout: float = 45.0,
  ) -> dict[str, Any]:
    _, q = self.send_request_async(method, params)
    try:
      msg = q.get(timeout=timeout)
    except queue.Empty as exc:
      raise TimeoutError(f"ACP call {method!r} timed out after {timeout}s") from exc
    if "error" in msg:
      raise RuntimeError(f"ACP error on {method!r}: {msg['error']}")
    return msg["result"]

  def collect_agent_text(self, since_index: int = 0) -> str:
    chunks: list[str] = []
    for n in self.notifications[since_index:]:
      if n.get("method") != "session/update":
        continue
      upd = n.get("params", {}).get("update", {})
      if upd.get("sessionUpdate") == "agent_message_chunk":
        content = upd.get("content", {})
        if content.get("type") == "text":
          chunks.append(content.get("text", ""))
    return "".join(chunks)

  def close(self) -> None:
    if self._proc is not None:
      try:
        if self._proc.stdin:
          self._proc.stdin.close()
      except OSError:
        pass
      try:
        self._proc.wait(timeout=5)
      except subprocess.TimeoutExpired:
        self._proc.terminate()
        try:
          self._proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
          self._proc.kill()
      self._proc = None
    if self._stderr_fh is not None:
      self._stderr_fh.close()
      self._stderr_fh = None
