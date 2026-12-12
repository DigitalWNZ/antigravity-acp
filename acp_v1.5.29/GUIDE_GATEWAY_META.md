# Guide 2: Antigravity ACP (`1.5.29+`) Enterprise Gateway via ACP In-Band `_meta.gateway`

## When to Use This Approach

Use the ACP in-band `authenticate(methodId="gateway", _meta.gateway)` protocol when:
* Your internal IDE issues **short-lived or per-user bearer tokens** (e.g., JWTs from an internal SSO service) and needs to **rotate tokens or headers dynamically without restarting** the `antigravity acp` process.
* You do **not** want gateway tokens exposed in process environment variables (`AGY_LLM_GATEWAY_API_KEY`) or written to disk (`settings.json`).
* Your IDE wants to offer Gateway as a selectable auth method alongside other ACP auth methods.

---

## 1. Prerequisites & Launch Flag

Because the opt-in `gateway` ACP auth method is currently rollout-gated, launch `antigravity acp` with `AGY_ACP_ENABLE_GATEWAY_AUTH=1` (accepts `1`, `true`, `yes`, or `on`):

```bash
export AGY_ACP_ENABLE_GATEWAY_AUTH=1
./bin/antigravity acp --process-per-session
```

> **Note:** If MDM `admin_settings.json` explicitly sets `"gateway": { "enabled": false }`, the `gateway` auth method is forbidden regardless of `AGY_ACP_ENABLE_GATEWAY_AUTH`. If MDM sets `"gateway": { "enabled": true }`, gateway mode is mandatory and `initialize` advertises `authMethods: []` (zero-touch).

---

## 2. ACP JSON-RPC Handshake & Auth Flow

### Step 1: Opt in during `initialize`

Your ACP client must advertise `clientCapabilities.auth._meta.gateway: true`:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "initialize",
  "params": {
    "protocolVersion": 1,
    "clientInfo": {
      "name": "internal-enterprise-ide",
      "version": "1.0.0"
    },
    "clientCapabilities": {
      "auth": {
        "_meta": {
          "gateway": true
        }
      }
    }
  }
}
```

**Expected `initialize` response excerpt:**

```json
{
  "authMethods": [
    { "id": "oauth-personal", "name": "Continue with Google", "description": "Log in with your Google account" },
    { "id": "gemini-api-key", "name": "Gemini API key", "description": "Use an API key with Gemini Developer API" },
    { "id": "agent-platform", "name": "Gemini Enterprise Agent Platform", "description": "..." },
    {
      "id": "gateway",
      "name": "AI API Gateway",
      "description": "Use a custom AI API Gateway",
      "_meta": {
        "gateway": {
          "protocol": "google",
          "restartRequired": "false"
        }
      }
    }
  ]
}
```

### Step 2: Call `authenticate` with `_meta.gateway`

Supply `baseUrl` (required) and `headers` (optional `map<string, string>`):

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "authenticate",
  "params": {
    "methodId": "gateway",
    "_meta": {
      "gateway": {
        "baseUrl": "https://gateway.corp.example.com",
        "headers": {
          "Authorization": "Bearer <short-lived-user-jwt>",
          "X-Cost-Center": "eng-platform-001",
          "Sso-Email": "alice@corp.example.com"
        }
      }
    }
  }
}
```

**Schema validation rules:**
* `_meta.gateway` must be a JSON object.
* `_meta.gateway.baseUrl` is required and must be a non-empty string.
* `_meta.gateway.headers` (optional) must be an object mapping non-empty header names to string values. Malformed payloads return JSON-RPC `-32602` (`Invalid params`).
* `User-Agent` in `headers` is ignored — Antigravity always emits its own attribution `User-Agent` containing `auth_method=gateway`.
* Credentials passed in `_meta.gateway` are **ephemeral (in-memory only)** and never persisted to disk.

### Step 3: Create Session & Prompt

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "session/new",
  "params": {
    "cwd": "/path/to/workspace",
    "mcpServers": []
  }
}
```

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "method": "session/prompt",
  "params": {
    "sessionId": "<sessionId>",
    "prompt": [
      { "type": "text", "text": "Explain main.py in one sentence." }
    ]
  }
}
```

### Step 4: Rotating Short-Lived Tokens Without Restart

Because `restartRequired` is `"false"`, when a user's JWT expires (or headers change), simply call `authenticate` again with `methodId: "gateway"` and the refreshed `_meta.gateway.headers` on the existing ACP connection.

---

## 3. Combining `_meta.gateway` with `wireProtocol`, CA Certs, or Models

`_meta.gateway` itself only carries `baseUrl` and `headers`. If your enterprise gateway also requires:
* OpenAI Chat Completions wire format → set `AGY_LLM_GATEWAY_WIRE_PROTOCOL=openai`
* Corporate root CA or mTLS → set `AGY_LLM_GATEWAY_CA_CERT` (and `AGY_LLM_GATEWAY_CLIENT_CERT` / `AGY_LLM_GATEWAY_CLIENT_KEY`)
* Static model allowlist → set `AGY_LLM_GATEWAY_MODELS`
* Corporate forward proxy → set `AGY_LLM_GATEWAY_PROXY_URL`

Antigravity automatically merges configuration across tiers using this precedence:

```text
MDM admin_settings.json  >  ACP _meta.gateway  >  AGY_LLM_GATEWAY_* env vars
```

* Header names are merged case-insensitively across tiers (higher tier wins on colliding names; lower tier can add non-colliding headers).
* Within a tier, an explicit `Authorization` entry in `headers` takes precedence over `apiKey`.

---

## 4. Minimal Python Example

```python
import os
from acp_client import ACPClient

env = os.environ.copy()
env["AGY_ACP_ENABLE_GATEWAY_AUTH"] = "1"

client = ACPClient(
    ["./bin/antigravity", "acp", "--process-per-session"],
    cwd=os.getcwd(),
    env=env,
)
client.start()
try:
    init = client.call("initialize", {
        "protocolVersion": 1,
        "clientInfo": {"name": "my-ide", "version": "1.0.0"},
        "clientCapabilities": {"auth": {"_meta": {"gateway": True}}},
    })
    assert any(m["id"] == "gateway" for m in init.get("authMethods", []))

    client.call("authenticate", {
        "methodId": "gateway",
        "_meta": {
            "gateway": {
                "baseUrl": "https://gateway.corp.example.com",
                "headers": {
                    "Authorization": "Bearer <short-lived-token>",
                    "X-Cost-Center": "eng-platform-001",
                    "Sso-Email": "alice@corp.example.com",
                },
            }
        },
    })

    sess = client.call("session/new", {"cwd": os.getcwd(), "mcpServers": []})
    client.call("session/prompt", {
        "sessionId": sess["sessionId"],
        "prompt": [{"type": "text", "text": "Hello from _meta.gateway!"}],
    })
finally:
    client.close()
```

---

## 5. Local Verification

Validate end-to-end against the included simulated gateway:

```bash
python3 demo_gateway.py
```

Look for **SCENARIO 1** (`ACP In-Band _meta.gateway (GenAI protocol + Custom Headers)` → `RESULT: PASS`).

---

## Quick Comparison: `AGY_LLM_GATEWAY_*` vs. `_meta.gateway`

| Aspect | `AGY_LLM_GATEWAY_*` Env Vars (Guide 1) | ACP `_meta.gateway` (Guide 2) |
| :--- | :--- | :--- |
| **Setup complexity** | Zero ACP client changes; works in any IDE | Requires `AGY_ACP_ENABLE_GATEWAY_AUTH=1` + `initialize` capability + `authenticate` call |
| **Token rotation** | Requires restarting ACP process | Dynamic rotation via re-calling `authenticate` (`restartRequired: "false"`) |
| **Secret handling** | Stored in subprocess environment | In-memory JSON-RPC only (not in env or disk) |
| **Config scope** | Full gateway options (`wireProtocol`, `models`, `caCertPath`, `mTLS`, `proxy`) | `baseUrl` + `headers` (merges with env/MDM for other options) |
| **Best for** | Standard IDEs (Zed, JetBrains) & static/MDM setups | Custom internal IDEs with short-lived per-user tokens |
