#!/usr/bin/env python3
"""End-to-end validation of Enterprise Model Gateway + Custom Headers in antigravity 1.5.29 ACP.

Tests two realistic enterprise integration scenarios against a local simulated
Enterprise Model Gateway:
  1. ACP in-band `_meta.gateway` auth (`genai` wire protocol) with custom headers
     (`Authorization`, `X-Cost-Center`, `Sso-Email`).
  2. Zero-touch env/MDM gateway config (`openai` wire protocol) via
     `AGY_LLM_GATEWAY_URL`, `AGY_LLM_GATEWAY_API_KEY`, `AGY_LLM_GATEWAY_WIRE_PROTOCOL`,
     `AGY_LLM_GATEWAY_HEADERS`, and `AGY_LLM_GATEWAY_MODELS`.
"""

from __future__ import annotations

import os
import tempfile

from acp_client import ACPClient
from mock_gateway import SimulatedEnterpriseGateway

DEMO_DIR = os.path.dirname(os.path.abspath(__file__))
ANTIGRAVITY_BIN = os.path.join(DEMO_DIR, "bin", "antigravity")


def _clean_env(gemini_dir: str, extra: dict[str, str]) -> dict[str, str]:
  env = {
      k: v
      for k, v in os.environ.items()
      if not k.startswith("AGY_")
      and k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GEMINI_HOME", "CLOUD_CODE_URL")
  }
  env["GEMINI_HOME"] = gemini_dir
  env["NO_PROXY"] = "127.0.0.1,localhost"
  env["no_proxy"] = "127.0.0.1,localhost"
  env.update(extra)
  return env


def _find_header(headers: dict[str, str], name: str) -> str:
  for k, v in headers.items():
    if k.lower() == name.lower():
      return v
  return ""


def run_scenario_inband_genai() -> None:
  print("\n============================================================")
  print("SCENARIO 1: ACP In-Band `_meta.gateway` (GenAI protocol + Custom Headers)")
  print("============================================================")
  token = "inband-gw-secret-token-123"
  with tempfile.TemporaryDirectory(prefix="acp-gw-genai-") as tmpdir:
    workspace = os.path.join(tmpdir, "workspace")
    gemini_dir = os.path.join(tmpdir, "gemini")
    os.makedirs(workspace)
    os.makedirs(gemini_dir)

    with SimulatedEnterpriseGateway(
        required_bearer=token, reply_prefix="GenAI Gateway Verified"
    ) as gw:
      env = _clean_env(gemini_dir, {"AGY_ACP_ENABLE_GATEWAY_AUTH": "1"})
      client = ACPClient(
          [
              ANTIGRAVITY_BIN,
              "acp",
              "--process-per-session",
              f"--gemini-dir={gemini_dir}",
              f"--log-file={os.path.join(tmpdir, 'acp.log')}",
          ],
          cwd=workspace,
          env=env,
          stderr_log=os.path.join(tmpdir, "stderr.log"),
      )
      client.start()
      try:
        init = client.call(
            "initialize",
            {
                "protocolVersion": 1,
                "clientInfo": {"name": "enterprise-ide-demo", "version": "1.0.0"},
                "clientCapabilities": {
                    "auth": {"_meta": {"gateway": True}},
                },
            },
        )
        methods = [m["id"] for m in init.get("authMethods", [])]
        print(f"  agentInfo    : {init.get('agentInfo')}")
        print(f"  authMethods  : {methods}")
        assert "gateway" in methods, f"Expected 'gateway' in authMethods, got {methods}"

        client.call(
            "authenticate",
            {
                "methodId": "gateway",
                "_meta": {
                    "gateway": {
                        "baseUrl": gw.base_url,
                        "headers": {
                            "Authorization": f"Bearer {token}",
                            "X-Cost-Center": "eng-platform-001",
                            "Sso-Email": "alice@customer-corp.com",
                        },
                    }
                },
            },
        )
        print("  authenticate : OK (methodId=gateway)")

        sess = client.call(
            "session/new",
            {"cwd": workspace, "mcpServers": []},
        )
        session_id = sess["sessionId"]
        print(f"  session/new  : {session_id}")

        start_idx = len(client.notifications)
        prompt_res = client.call(
            "session/prompt",
            {
                "sessionId": session_id,
                "prompt": [{"type": "text", "text": "Reply with hello from gateway."}],
            },
            timeout=60.0,
        )
        reply = client.collect_agent_text(start_idx)
        print(f"  stopReason   : {prompt_res.get('stopReason')}")
        print(f"  agent reply  : {reply.strip()}")

        reqs = gw.recorder.snapshot()
        gen_reqs = [r for r in reqs if r["method"] == "POST"]
        assert gen_reqs, f"Gateway received no POST inference requests! All reqs: {reqs}"
        last_post = gen_reqs[-1]
        hdrs = last_post["headers"]
        print(f"  gateway POST : {last_post['path']}")
        print(f"  Authorization: {_find_header(hdrs, 'Authorization')}")
        print(f"  X-Cost-Center: {_find_header(hdrs, 'X-Cost-Center')}")
        print(f"  Sso-Email    : {_find_header(hdrs, 'Sso-Email')}")
        print(f"  User-Agent   : {_find_header(hdrs, 'User-Agent')}")

        assert _find_header(hdrs, "Authorization") == f"Bearer {token}"
        assert _find_header(hdrs, "X-Cost-Center") == "eng-platform-001"
        assert _find_header(hdrs, "Sso-Email") == "alice@customer-corp.com"
        assert "auth_method=gateway" in _find_header(hdrs, "User-Agent")
        assert "GenAI Gateway Verified" in reply
        print("  RESULT       : PASS")
      finally:
        client.close()


def run_scenario_env_openai() -> None:
  print("\n============================================================")
  print("SCENARIO 2: Zero-Touch Env Gateway (OpenAI Wire Protocol + Custom Headers)")
  print("============================================================")
  token = "openai-gw-secret-token-456"
  with tempfile.TemporaryDirectory(prefix="acp-gw-openai-") as tmpdir:
    workspace = os.path.join(tmpdir, "workspace")
    gemini_dir = os.path.join(tmpdir, "gemini")
    os.makedirs(workspace)
    os.makedirs(gemini_dir)

    with SimulatedEnterpriseGateway(
        required_bearer=token, reply_prefix="OpenAI Gateway Verified"
    ) as gw:
      env = _clean_env(
          gemini_dir,
          {
              "AGY_LLM_GATEWAY_URL": gw.base_url,
              "AGY_LLM_GATEWAY_API_KEY": token,
              "AGY_LLM_GATEWAY_WIRE_PROTOCOL": "openai",
              "AGY_LLM_GATEWAY_HEADERS": (
                  "X-Cost-Center: ai-core-99, Sso-Email: bob@customer-corp.com"
              ),
              "AGY_LLM_GATEWAY_MODELS": "custom-gemini-4-pro",
          },
      )
      client = ACPClient(
          [
              ANTIGRAVITY_BIN,
              "acp",
              "--process-per-session",
              f"--gemini-dir={gemini_dir}",
              f"--log-file={os.path.join(tmpdir, 'acp.log')}",
          ],
          cwd=workspace,
          env=env,
          stderr_log=os.path.join(tmpdir, "stderr.log"),
      )
      client.start()
      try:
        init = client.call(
            "initialize",
            {
                "protocolVersion": 1,
                "clientInfo": {"name": "enterprise-ide-demo", "version": "1.0.0"},
                "clientCapabilities": {},
            },
        )
        print(f"  agentInfo    : {init.get('agentInfo')}")

        sess = client.call(
            "session/new",
            {"cwd": workspace, "mcpServers": []},
        )
        session_id = sess["sessionId"]
        print(f"  session/new  : {session_id} (zero-touch, no interactive login)")

        start_idx = len(client.notifications)
        prompt_res = client.call(
            "session/prompt",
            {
                "sessionId": session_id,
                "prompt": [{"type": "text", "text": "Reply with hello via OpenAI gateway."}],
            },
            timeout=60.0,
        )
        reply = client.collect_agent_text(start_idx)
        print(f"  stopReason   : {prompt_res.get('stopReason')}")
        print(f"  agent reply  : {reply.strip()}")

        reqs = gw.recorder.snapshot()
        post_reqs = [r for r in reqs if r["method"] == "POST"]
        assert post_reqs, f"Gateway received no POST requests! All reqs: {reqs}"
        last_post = post_reqs[-1]
        hdrs = last_post["headers"]
        print(f"  gateway POST : {last_post['path']}")
        print(f"  Authorization: {_find_header(hdrs, 'Authorization')}")
        print(f"  X-Cost-Center: {_find_header(hdrs, 'X-Cost-Center')}")
        print(f"  Sso-Email    : {_find_header(hdrs, 'Sso-Email')}")
        print(f"  User-Agent   : {_find_header(hdrs, 'User-Agent')}")

        assert "/chat/completions" in last_post["path"], f"Expected OpenAI /chat/completions, got {last_post['path']}"
        assert _find_header(hdrs, "Authorization") == f"Bearer {token}"
        assert _find_header(hdrs, "X-Cost-Center") == "ai-core-99"
        assert _find_header(hdrs, "Sso-Email") == "bob@customer-corp.com"
        assert "auth_method=gateway" in _find_header(hdrs, "User-Agent")
        assert "OpenAI Gateway Verified" in reply
        print("  RESULT       : PASS")
      finally:
        client.close()


if __name__ == "__main__":
  run_scenario_inband_genai()
  run_scenario_env_openai()
  print("\nALL ENTERPRISE GATEWAY SCENARIOS PASSED!")
