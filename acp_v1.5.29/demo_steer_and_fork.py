#!/usr/bin/env python3
"""Live end-to-end demo of Mid-Turn Steering (`steer`) and Session Forking (`session/fork`)
in `antigravity-acp` 1.5.29 (`antigravity acp --process-per-session`).

By default, runs against a local simulated Enterprise Model Gateway (OpenAI wire
protocol) so it works offline with zero credentials and inspects the exact LLM
conversation history sent by Antigravity on every turn.

Pass `--real-auth` to run against your already-authenticated Gemini Enterprise /
WIF / Google account instead of the local mock gateway.

Scenarios verified:
  1. `initialize` advertises `sessionCapabilities.fork`.
  2. Mid-turn `steer`: sending a concurrent `session/prompt` while turn 1 is
     still running steers the live cascade (`req_1` resolves with `end_turn`
     when superseded; `req_2` takes over and completes the steered turn).
  3. Whole-conversation `session/fork`: branches from the end of a 2-turn
     session and preserves BOTH Turn 1 (`ALPHA=111`) and Turn 2 (`BETA=222`).
  4. Per-turn `session/fork` via `_meta.jetbrains.air.fork` (`messageId`):
     branches right after Turn 1 so the forked session sees `ALPHA=111` and
     does NOT see `BETA=222`.
  5. Negative check: unknown `messageId` in `_meta.jetbrains.air.fork` returns
     JSON-RPC error `-32602` (Invalid Params).
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import queue
import tempfile
import threading
import time
from typing import Any

from acp_client import ACPClient

DEMO_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BIN = os.path.join(DEMO_DIR, "bin", "antigravity")


def _clean_env(gemini_dir: str | None, extra: dict[str, str]) -> dict[str, str]:
  env = {
      k: v
      for k, v in os.environ.items()
      if not k.startswith("AGY_")
      and k
      not in (
          "GEMINI_API_KEY",
          "GOOGLE_API_KEY",
          "GOOGLE_APPLICATION_CREDENTIALS",
          "GEMINI_HOME",
          "CLOUD_CODE_URL",
      )
  }
  if gemini_dir is not None:
    env["GEMINI_HOME"] = gemini_dir
  env["NO_PROXY"] = "127.0.0.1,localhost"
  env["no_proxy"] = "127.0.0.1,localhost"
  env.update(extra)
  return env


def _extract_user_texts(body: Any) -> list[str]:
  """Extracts user message strings from an OpenAI Chat Completions payload."""
  if not isinstance(body, dict):
    return []
  out: list[str] = []
  for msg in body.get("messages", []):
    if msg.get("role") != "user":
      continue
    content = msg.get("content", "")
    if isinstance(content, str):
      out.append(content)
    elif isinstance(content, list):
      parts = [
          p.get("text", "")
          for p in content
          if isinstance(p, dict) and p.get("type") == "text"
      ]
      if parts:
        out.append("\n".join(parts))
  return out


class SteerForkMockGateway:
  """Local OpenAI-protocol mock gateway that echoes seen context and can pause a slow turn."""

  def __init__(self, *, slow_delay_s: float = 2.0) -> None:
    self.slow_delay_s = slow_delay_s
    self.slow_req_started = threading.Event()
    self._lock = threading.Lock()
    self.post_bodies: list[dict[str, Any]] = []
    self._slow_delayed_once = False

    gw = self

    class Handler(BaseHTTPRequestHandler):
      protocol_version = "HTTP/1.1"

      def log_message(self, fmt: str, *args: Any) -> None:
        return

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
        self._send_json({
            "object": "list",
            "data": [
                {
                    "id": "demo-steer-fork-model",
                    "object": "model",
                    "owned_by": "mock-gateway",
                }
            ],
        })

      def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b""
        body = json.loads(raw.decode("utf-8")) if raw else {}
        user_texts = _extract_user_texts(body)
        joined = "\n".join(user_texts)
        # Distinguish the main agentic turn (which declares tools) from
        # background helper calls like conversation title generation.
        is_main_turn = bool(body.get("tools"))

        with gw._lock:
          if is_main_turn:
            gw.post_bodies.append(body)
          should_pause = (
              is_main_turn
              and "SLOW_TASK" in joined
              and "STEER_NOW" not in joined
              and not gw._slow_delayed_once
          )
          if should_pause:
            gw._slow_delayed_once = True

        if should_pause:
          # Signal the test client that Turn 1 is actively executing, then pause
          # so the client can send a concurrent `session/prompt` mid-turn.
          gw.slow_req_started.set()
          time.sleep(gw.slow_delay_s)

        markers = []
        for tag in ("ALPHA=111", "BETA=222", "SLOW_TASK", "STEER_NOW"):
          if tag in joined:
            markers.append(tag)
        reply_text = (
            f"MockGateway reply | seen_markers={markers} | "
            f"user_msg_count={len(user_texts)}"
        )

        model = body.get("model", "demo-steer-fork-model")
        if body.get("stream"):
          chunk1 = json.dumps({
              "id": "chatcmpl-demo",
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
              "id": "chatcmpl-demo",
              "object": "chat.completion.chunk",
              "created": int(time.time()),
              "model": model,
              "choices": [{
                  "index": 0,
                  "delta": {},
                  "finish_reason": "stop",
              }],
              "usage": {
                  "prompt_tokens": 20,
                  "completion_tokens": 15,
                  "total_tokens": 35,
              },
          })
          self._send_sse([chunk1, chunk2, "[DONE]"])
        else:
          self._send_json({
              "id": "chatcmpl-demo",
              "object": "chat.completion",
              "created": int(time.time()),
              "model": model,
              "choices": [{
                  "index": 0,
                  "message": {"role": "assistant", "content": reply_text},
                  "finish_reason": "stop",
              }],
              "usage": {
                  "prompt_tokens": 20,
                  "completion_tokens": 15,
                  "total_tokens": 35,
              },
          })

    self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    self.port = self._server.server_address[1]
    self.base_url = f"http://127.0.0.1:{self.port}"
    self._thread = threading.Thread(
        target=self._server.serve_forever, daemon=True
    )

  def __enter__(self) -> "SteerForkMockGateway":
    self._thread.start()
    return self

  def __exit__(self, *_: Any) -> None:
    self._server.shutdown()
    self._server.server_close()

  def last_post_joined_user_text(self) -> str:
    with self._lock:
      if not self.post_bodies:
        return ""
      return "\n".join(_extract_user_texts(self.post_bodies[-1]))


def collect_session_chunks(
    client: ACPClient, session_id: str, since_index: int = 0
) -> tuple[str, list[str]]:
  """Returns (concatenated agent text, distinct messageIds) for `session_id`."""
  texts: list[str] = []
  msg_ids: list[str] = []
  for n in client.notifications[since_index:]:
    if n.get("method") != "session/update":
      continue
    params = n.get("params", {})
    if params.get("sessionId") != session_id:
      continue
    upd = params.get("update", {})
    if upd.get("sessionUpdate") == "agent_message_chunk":
      mid = upd.get("messageId")
      if mid and mid not in msg_ids:
        msg_ids.append(mid)
      content = upd.get("content", {})
      if content.get("type") == "text":
        texts.append(content.get("text", ""))
  return "".join(texts), msg_ids


def run_demo(antigravity_bin: str, *, real_auth: bool) -> None:
  if not os.path.exists(antigravity_bin):
    raise SystemExit(
        f"Binary not found at {antigravity_bin}. Run ./download_acp.sh first or pass --bin."
    )

  with tempfile.TemporaryDirectory(prefix="acp-steer-fork-") as tmpdir:
    workspace = os.path.join(tmpdir, "workspace")
    os.makedirs(workspace)

    gw_ctx: SteerForkMockGateway | None = None
    if real_auth:
      env = dict(os.environ)
      cmd = [
          antigravity_bin,
          "acp",
          "--process-per-session",
          f"--log-file={os.path.join(tmpdir, 'acp.log')}",
      ]
      mode_label = "REAL AUTH (using your existing local login)"
    else:
      gemini_dir = os.path.join(tmpdir, "gemini")
      os.makedirs(gemini_dir)
      gw_ctx = SteerForkMockGateway(slow_delay_s=2.0)
      gw_ctx.__enter__()
      env = _clean_env(
          gemini_dir,
          {
              "AGY_LLM_GATEWAY_URL": gw_ctx.base_url,
              "AGY_LLM_GATEWAY_API_KEY": "steer-fork-demo-token",
              "AGY_LLM_GATEWAY_WIRE_PROTOCOL": "openai",
              "AGY_LLM_GATEWAY_MODELS": "demo-steer-fork-model",
          },
      )
      cmd = [
          antigravity_bin,
          "acp",
          "--process-per-session",
          f"--gemini-dir={gemini_dir}",
          f"--log-file={os.path.join(tmpdir, 'acp.log')}",
      ]
      mode_label = f"MOCK GATEWAY ({gw_ctx.base_url})"

    print(f"\nMode  : {mode_label}")
    print(f"Binary: {antigravity_bin}")

    client = ACPClient(
        cmd,
        cwd=workspace,
        env=env,
        stderr_log=os.path.join(tmpdir, "stderr.log"),
    )
    client.start()
    try:
      # ------------------------------------------------------------------
      # 1. Initialize & check capabilities
      # ------------------------------------------------------------------
      print("\n=== 1. INITIALIZE & CAPABILITY CHECK ===")
      init = client.call(
          "initialize",
          {
              "protocolVersion": 1,
              "clientInfo": {"name": "steer-fork-demo", "version": "1.0.0"},
              "clientCapabilities": {},
          },
      )
      sess_caps = init.get("agentCapabilities", {}).get(
          "sessionCapabilities", {}
      )
      print(f"  agentInfo          : {init.get('agentInfo')}")
      print(f"  sessionCapabilities: {list(sess_caps.keys())}")
      assert "fork" in sess_caps, f"Expected 'fork' in {sess_caps}"
      print("  CHECK 1            : PASS (`fork` capability advertised)")

      # ------------------------------------------------------------------
      # 2. Mid-turn Steering (`steer`)
      # ------------------------------------------------------------------
      print("\n=== 2. MID-TURN STEERING (CONCURRENT `session/prompt`) ===")
      steer_sess = client.call(
          "session/new", {"cwd": workspace, "mcpServers": []}
      )["sessionId"]
      print(f"  session/new        : {steer_sess}")

      t0 = time.monotonic()
      idx_steer = len(client.notifications)
      prompt1_text = (
          "SLOW_TASK: Write a very detailed 400-word explanation of how TCP "
          "congestion control works step by step."
          if real_auth
          else "SLOW_TASK: start long analysis"
      )
      req1_id, q1 = client.send_request_async(
          "session/prompt",
          {
              "sessionId": steer_sess,
              "prompt": [{"type": "text", "text": prompt1_text}],
          },
      )
      print(f"  [+{time.monotonic()-t0:4.2f}s] Sent prompt #1 (id={req1_id}): SLOW_TASK")

      if gw_ctx is not None:
        assert gw_ctx.slow_req_started.wait(
            timeout=20.0
        ), "Mock gateway never received prompt #1"
        # Give Antigravity a short beat to enter the live running turn state.
        time.sleep(0.35)
      else:
        # In real-auth mode, wait until the first chunk starts streaming or 1.5s.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
          txt, _ = collect_session_chunks(client, steer_sess, idx_steer)
          if txt:
            break
          time.sleep(0.15)

      assert q1.empty(), "Prompt #1 finished before we could send the steer!"

      prompt2_text = (
          "STEER_NOW: Stop explaining TCP and instead just reply with the "
          "single word STEER_OK."
          if real_auth
          else "STEER_NOW: pivot to option B"
      )
      req2_id, q2 = client.send_request_async(
          "session/prompt",
          {
              "sessionId": steer_sess,
              "prompt": [{"type": "text", "text": prompt2_text}],
          },
      )
      print(
          f"  [+{time.monotonic()-t0:4.2f}s] Sent concurrent steer prompt #2 "
          f"(id={req2_id}) while prompt #1 is STILL running!"
      )

      res1 = q1.get(timeout=45.0)
      t_res1 = time.monotonic() - t0
      print(
          f"  [+{t_res1:4.2f}s] Prompt #1 resolved (superseded): {res1.get('result') or res1.get('error')}"
      )
      assert "error" not in res1, f"Prompt #1 errored: {res1}"
      assert res1["result"].get("stopReason") == "end_turn"

      res2 = q2.get(timeout=45.0)
      t_res2 = time.monotonic() - t0
      print(
          f"  [+{t_res2:4.2f}s] Prompt #2 resolved (steer owner): {res2.get('result') or res2.get('error')}"
      )
      assert "error" not in res2, f"Prompt #2 errored: {res2}"
      assert res2["result"].get("stopReason") == "end_turn"

      steer_reply, _ = collect_session_chunks(client, steer_sess, idx_steer)
      print(f"  combined reply     : {steer_reply.strip()[:220]}")
      if gw_ctx is not None:
        last_ctx = gw_ctx.last_post_joined_user_text()
        assert "STEER_NOW" in last_ctx, f"Steer text missing from LLM ctx: {last_ctx}"
        assert "STEER_NOW" in steer_reply
      print("  CHECK 2            : PASS (mid-turn steer superseded prompt #1 & completed)")

      # ------------------------------------------------------------------
      # 3. Build a 2-turn parent session to test BOTH fork modes
      # ------------------------------------------------------------------
      print("\n=== 3. BUILD 2-TURN PARENT SESSION ===")
      parent_id = client.call(
          "session/new", {"cwd": workspace, "mcpServers": []}
      )["sessionId"]
      print(f"  parent sessionId   : {parent_id}")

      idx_t1 = len(client.notifications)
      client.call(
          "session/prompt",
          {
              "sessionId": parent_id,
              "prompt": [{
                  "type": "text",
                  "text": "Remember this exact token for later: ALPHA=111. Reply 'Got ALPHA'.",
              }],
          },
          timeout=60.0,
      )
      t1_text, t1_ids = collect_session_chunks(client, parent_id, idx_t1)
      assert t1_ids, "Turn 1 did not emit a messageId on agent_message_chunk!"
      msg_id_turn1 = t1_ids[-1]
      print(f"  Turn 1 messageId   : {msg_id_turn1} | reply: {t1_text.strip()[:120]}")

      idx_t2 = len(client.notifications)
      client.call(
          "session/prompt",
          {
              "sessionId": parent_id,
              "prompt": [{
                  "type": "text",
                  "text": "Remember this second token too: BETA=222. Reply 'Got BETA'.",
              }],
          },
          timeout=60.0,
      )
      t2_text, t2_ids = collect_session_chunks(client, parent_id, idx_t2)
      assert t2_ids, "Turn 2 did not emit a messageId on agent_message_chunk!"
      msg_id_turn2 = t2_ids[-1]
      print(f"  Turn 2 messageId   : {msg_id_turn2} | reply: {t2_text.strip()[:120]}")
      assert msg_id_turn1 != msg_id_turn2

      # ------------------------------------------------------------------
      # 4. Whole-conversation `session/fork`
      # ------------------------------------------------------------------
      print("\n=== 4. WHOLE-CONVERSATION `session/fork` ===")
      fork_full_res = client.call(
          "session/fork",
          {"sessionId": parent_id, "cwd": workspace},
      )
      fork_full_id = fork_full_res["sessionId"]
      print(f"  forked sessionId   : {fork_full_id} (from end of {parent_id})")
      assert fork_full_id != parent_id

      idx_ff = len(client.notifications)
      client.call(
          "session/prompt",
          {
              "sessionId": fork_full_id,
              "prompt": [{
                  "type": "text",
                  "text": "List every ALPHA=... and BETA=... token you remember from earlier in this session.",
              }],
          },
          timeout=60.0,
      )
      ff_reply, _ = collect_session_chunks(client, fork_full_id, idx_ff)
      print(f"  whole-fork reply   : {ff_reply.strip()[:200]}")
      if gw_ctx is not None:
        ff_ctx = gw_ctx.last_post_joined_user_text()
        assert "ALPHA=111" in ff_ctx and "BETA=222" in ff_ctx, (
            f"Whole fork should inherit both tokens, got: {ff_ctx}"
        )
      else:
        assert "ALPHA=111" in ff_reply and "BETA=222" in ff_reply
      print("  CHECK 4            : PASS (whole-conversation fork sees ALPHA=111 AND BETA=222)")

      # ------------------------------------------------------------------
      # 5. Per-turn `session/fork` at Turn 1 (`_meta.jetbrains.air.fork`)
      # ------------------------------------------------------------------
      print("\n=== 5. PER-TURN `session/fork` AT TURN 1 (`messageId`) ===")
      fork_t1_res = client.call(
          "session/fork",
          {
              "sessionId": parent_id,
              "cwd": workspace,
              "_meta": {
                  "jetbrains": {
                      "air": {
                          "fork": {
                              "version": 1,
                              "messageId": msg_id_turn1,
                          }
                      }
                  }
              },
          },
      )
      fork_t1_id = fork_t1_res["sessionId"]
      print(
          f"  forked sessionId   : {fork_t1_id} (branched right after {msg_id_turn1})"
      )
      assert fork_t1_id not in (parent_id, fork_full_id)

      idx_ft1 = len(client.notifications)
      client.call(
          "session/prompt",
          {
              "sessionId": fork_t1_id,
              "prompt": [{
                  "type": "text",
                  "text": "List every ALPHA=... and BETA=... token you remember. Say NONE if a token was never mentioned.",
              }],
          },
          timeout=60.0,
      )
      ft1_reply, _ = collect_session_chunks(client, fork_t1_id, idx_ft1)
      print(f"  turn-1 fork reply  : {ft1_reply.strip()[:200]}")
      if gw_ctx is not None:
        ft1_ctx = gw_ctx.last_post_joined_user_text()
        assert "ALPHA=111" in ft1_ctx, f"Expected ALPHA=111 in Turn-1 fork: {ft1_ctx}"
        assert "BETA=222" not in ft1_ctx, (
            f"BETA=222 should NOT exist in Turn-1 fork! Got: {ft1_ctx}"
        )
      else:
        assert "ALPHA=111" in ft1_reply and "BETA=222" not in ft1_reply
      print("  CHECK 5            : PASS (per-turn fork sees ALPHA=111 and EXCLUDES BETA=222)")

      # ------------------------------------------------------------------
      # 6. Negative check: invalid `messageId` -> JSON-RPC -32602
      # ------------------------------------------------------------------
      print("\n=== 6. INVALID `messageId` REJECTION CHECK ===")
      _, q_bad = client.send_request_async(
          "session/fork",
          {
              "sessionId": parent_id,
              "cwd": workspace,
              "_meta": {
                  "jetbrains": {
                      "air": {
                          "fork": {
                              "version": 1,
                              "messageId": "nonexistent-msg-id",
                          }
                      }
                  }
              },
          },
      )
      bad_resp = q_bad.get(timeout=15.0)
      print(f"  response           : {bad_resp}")
      assert "error" in bad_resp and bad_resp["error"]["code"] == -32602, (
          f"Expected JSON-RPC -32602, got: {bad_resp}"
      )
      print("  CHECK 6            : PASS (rejected unknown messageId with -32602)")

      print("\nALL STEER + SESSION FORK CHECKS PASSED!")
    finally:
      client.close()
      if gw_ctx is not None:
        gw_ctx.__exit__(None, None, None)


def main() -> None:
  parser = argparse.ArgumentParser(
      description="Demo mid-turn steer and session/fork in antigravity-acp 1.5.29"
  )
  parser.add_argument(
      "--bin",
      default=DEFAULT_BIN,
      help=f"Path to antigravity binary (default: {DEFAULT_BIN})",
  )
  parser.add_argument(
      "--real-auth",
      action="store_true",
      help="Run against your real logged-in Antigravity account instead of the local mock gateway.",
  )
  args = parser.parse_args()
  run_demo(args.bin, real_auth=args.real_auth)


if __name__ == "__main__":
  main()
