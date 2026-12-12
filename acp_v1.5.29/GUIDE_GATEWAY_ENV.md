# Guide 1: Antigravity ACP (`1.5.29+`) Enterprise Gateway via `AGY_LLM_GATEWAY_*` Environment Variables

## When to Use This Approach

Use `AGY_LLM_GATEWAY_*` environment variables when:
* Your gateway URL, API key/token, and headers are known when the IDE launches `antigravity acp`.
* You want **zero-touch startup** — no interactive Google login prompt and **no extra ACP `authenticate` client code required**.
* You want to configure standard ACP IDEs (JetBrains, Zed, Xcode, or custom ACP harnesses) purely through launch environment variables (or enterprise MDM `admin_settings.json`).

> **Upgrading from v1.3.x–v1.5.2 (`agy_acp_server.par`)?**
> Starting with `1.5.29`, the ACP registry ships a single unified `./antigravity` binary launched with `acp --process-per-session`. You **no longer** need `localharness_external`, `ANTIGRAVITY_HARNESS_PATH`, or writing `{"auth": {"type": "gateway"}}` into `~/.gemini/antigravity-acp/settings.json`. Both `genai` and `openai` wire protocols are now supported.

---

## 1. Download the `antigravity-acp` Binary

Fetch the latest manifest from the [ACP Registry](https://github.com/agentclientprotocol/registry/blob/main/antigravity-acp/agent.json) or run:

```bash
bash download_acp.sh
```

Launch command used by ACP clients:

```bash
./bin/antigravity acp --process-per-session
```

---

## 2. Environment Variable Reference

| Variable | Required | Description | Example |
| :--- | :--- | :--- | :--- |
| `AGY_LLM_GATEWAY_URL` | **Yes** | Enterprise gateway base URL (`https://...`, or `http://127.0.0.1:...` / `http://localhost:...` for local testing). | `https://gateway.corp.example.com` |
| `AGY_LLM_GATEWAY_API_KEY` | Recommended | Gateway bearer token, sent as `Authorization: Bearer <key>`. *(If an explicit `Authorization` header is set in `AGY_LLM_GATEWAY_HEADERS`, that header takes precedence.)* | `gw_live_xxxxxxxx` |
| `AGY_LLM_GATEWAY_WIRE_PROTOCOL` | No | Wire format spoken by your gateway: `genai` (default, `POST /v1beta/models/...`) or `openai` (`POST /v1/chat/completions`). | `openai` |
| `AGY_LLM_GATEWAY_HEADERS` | No | Custom HTTP headers attached to every gateway request (comma- or newline-separated `Key: Value`). Reserved headers (`User-Agent`, `Host`, `Content-Length`, `Content-Type`, `Transfer-Encoding`, `Connection`) are ignored. | `X-Cost-Center: eng-001, Sso-Email: alice@corp.example.com` |
| `AGY_LLM_GATEWAY_MODELS` | No | Comma-separated static list of model IDs exposed in the picker (disables gateway `/models` discovery). | `gemini-3.8-flash,gemini-3.1-pro-preview` |
| `AGY_LLM_GATEWAY_EXTRA_MODELS` | No | Comma-separated extra model IDs appended to discovered models without disabling discovery. | `custom-gemini-4-pro` |
| `AGY_LLM_GATEWAY_TIER_FLASH_LITE` | No | Override model ID for fast utility operations. | `gemini-3.8-flash-lite` |
| `AGY_LLM_GATEWAY_TIER_FLASH` | No | Override model ID for primary interactive agent turns. | `gemini-3.8-flash` |
| `AGY_LLM_GATEWAY_TIER_PRO` | No | Override model ID for complex reasoning/planning. | `gemini-3.1-pro-preview` |
| `AGY_LLM_GATEWAY_CA_CERT` | No | Path to corporate root CA PEM bundle for gateway TLS verification. | `/etc/ssl/certs/corp-root-ca.pem` |
| `AGY_LLM_GATEWAY_CLIENT_CERT` | No | Path to PEM client certificate for mTLS to the gateway host (must pair with `AGY_LLM_GATEWAY_CLIENT_KEY`). | `/path/to/client.crt` |
| `AGY_LLM_GATEWAY_CLIENT_KEY` | No | Path to PEM private key for mTLS. | `/path/to/client.key` |
| `AGY_LLM_GATEWAY_PROXY_URL` | No | Forward proxy URL for enterprise egress (`http://...`, `https://...`, or `socks5://...`). | `http://proxy.corp.example.com:8080` |

---

## 3. Configuration Examples

### Option A: GenAI Wire Protocol (Default)

Requests are sent to `POST <URL>/v1beta/models/<model>:streamGenerateContent?alt=sse` and model discovery calls `GET <URL>/v1beta/models`.

```bash
export AGY_LLM_GATEWAY_URL="https://gateway.corp.example.com"
export AGY_LLM_GATEWAY_API_KEY="gw-secret-token"
export AGY_LLM_GATEWAY_WIRE_PROTOCOL="genai"
export AGY_LLM_GATEWAY_HEADERS="X-Cost-Center: eng-platform, Sso-Email: alice@corp.example.com"

./bin/antigravity acp --process-per-session
```

### Option B: OpenAI Chat Completions Wire Protocol

Requests are sent to `POST <URL>/v1/chat/completions` and model discovery calls `GET <URL>/v1/models`.

```bash
export AGY_LLM_GATEWAY_URL="https://gateway.corp.example.com"
export AGY_LLM_GATEWAY_API_KEY="gw-secret-token"
export AGY_LLM_GATEWAY_WIRE_PROTOCOL="openai"
export AGY_LLM_GATEWAY_HEADERS="X-Cost-Center: ai-core-99, Sso-Email: bob@corp.example.com"
export AGY_LLM_GATEWAY_MODELS="custom-gemini-4-pro,gemini-3.8-flash"

./bin/antigravity acp --process-per-session
```

### Option C: IDE `agent_servers` JSON Configuration (e.g., Zed / JetBrains Custom ACP)

```json
{
  "agent_servers": {
    "Antigravity Enterprise": {
      "command": "/path/to/antigravity",
      "args": ["acp", "--process-per-session"],
      "env": {
        "AGY_LLM_GATEWAY_URL": "https://gateway.corp.example.com",
        "AGY_LLM_GATEWAY_API_KEY": "gw-secret-token",
        "AGY_LLM_GATEWAY_WIRE_PROTOCOL": "openai",
        "AGY_LLM_GATEWAY_HEADERS": "X-Cost-Center: eng-platform, Sso-Email: alice@corp.example.com",
        "AGY_LLM_GATEWAY_CA_CERT": "/etc/ssl/certs/corp-root-ca.pem"
      }
    }
  }
}
```

### Option D: Fleet-Wide MDM Enforcement (`admin_settings.json`)

For IT-managed fleets, place `admin_settings.json` at:
* **Linux:** `/etc/antigravity/admin_settings.json`
* **macOS:** `/Library/Application Support/Antigravity/admin_settings.json`
* **Windows:** `%ProgramData%\Antigravity\admin_settings.json`

```json
{
  "caCertPath": "/etc/ssl/certs/corp-root-ca.pem",
  "gateway": {
    "enabled": true,
    "url": "https://gateway.corp.example.com",
    "wireProtocol": "genai",
    "apiKey": "gw-secret-token",
    "customHeaders": {
      "X-Cost-Center": "eng-platform",
      "X-Corporate-BU": "cloud-engineering"
    }
  },
  "models": {
    "defaultModelId": "gemini-3.8-flash",
    "list": [
      { "modelId": "gemini-3.8-flash", "displayName": "Gemini 3.8 Flash" },
      { "modelId": "gemini-3.1-pro-preview", "displayName": "Gemini 3.1 Pro" }
    ]
  }
}
```

> **Precedence:** `MDM admin_settings.json` > ACP `_meta.gateway` > `AGY_LLM_GATEWAY_*` env vars > user `settings.json`.
> When MDM sets `"gateway": { "enabled": true }`, all other auth methods (Google OAuth, API key, Vertex ADC) are disabled and `initialize` advertises an empty `authMethods: []` list (zero-touch mandatory gateway).

---

## 4. ACP Client Call Sequence (Zero-Touch)

With `AGY_LLM_GATEWAY_URL` set, the ACP client does **not** need to call `authenticate`:

1. `initialize` → returns `agentInfo` and capabilities.
2. `session/new` → immediately creates an authenticated gateway session.
3. `session/prompt` → routes inference directly to your gateway with your headers.

---

## 5. Enterprise Gateway Backend Requirements

To ensure traffic is properly attributed to your organization's **Gemini Enterprise** agreement (rather than uncommitted raw API consumption), your gateway **must preserve and forward** these headers emitted automatically by Antigravity when calling Google Cloud (`aiplatform.googleapis.com`):

* `User-Agent`: `antigravity/cli/<VERSION> (aidev_client; ...; auth_method=gateway; ...)`
* `X-Goog-Api-Client`: Antigravity SDK/client attribution header

Your gateway authenticates upstream to Google Cloud using a Service Account granted `roles/aiplatform.user`.

---

## 6. Local Verification

Validate end-to-end against the included simulated gateway (no real enterprise gateway required):

```bash
python3 demo_gateway.py
```

Look for **SCENARIO 2** (`Zero-Touch Env Gateway (OpenAI Wire Protocol + Custom Headers)` → `RESULT: PASS`).
