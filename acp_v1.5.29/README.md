# Antigravity ACP (`1.5.29+`) — Enterprise Gateway & WIF Validation Demo

Self-contained demo and test harness validating the updated `antigravity-acp` binary from the [GitHub ACP Registry](https://github.com/agentclientprotocol/registry/blob/main/antigravity-acp/agent.json) (`./antigravity acp --process-per-session`) for:

1. **Enterprise Model Gateway + Custom Headers** (simulated local gateway, both `genai` and `openai` wire protocols).
2. **Native ACP WIF (Workforce Identity Federation / BYOID) Authentication for Gemini Enterprise** (automated onboarding + WIF OAuth flow check, plus interactive real-browser mode).
3. **Mid-Turn Steering (`steer`) & Session Forking (`session/fork`)** — concurrent-prompt mid-turn steer, whole-conversation fork, per-turn fork via `_meta.jetbrains.air.fork` (`messageId`), and invalid `messageId` rejection.

---

## Quick Start

```bash
# 1. Download & SHA-256 verify the latest antigravity-acp binary from the GitHub ACP registry
bash download_acp.sh

# 2. Run all automated validations (Enterprise Gateway + Native ACP WIF + Steer & Fork)
bash run_all_demos.sh
```

No external packages required — uses only Python 3 standard library.

---

## Guides

* [GUIDE_ZED_SETUP.md](./GUIDE_ZED_SETUP.md) — End-to-end setup of Antigravity ACP (`1.5.29+`) in **Zed** from scratch (WIF, standard Google, and Enterprise Gateway)
* [GUIDE_WIF.md](./GUIDE_WIF.md) — Gemini Enterprise subscription via ACP + WIF (BYOID) & optional MDM `authControls`
* [GUIDE_GATEWAY_ENV.md](./GUIDE_GATEWAY_ENV.md) — Enterprise Model Gateway setup via `AGY_LLM_GATEWAY_*` environment variables & MDM `admin_settings.json`
* [GUIDE_GATEWAY_META.md](./GUIDE_GATEWAY_META.md) — Enterprise Model Gateway setup via ACP in-band `_meta.gateway` (for custom IDEs with dynamic token rotation)

---

## What Each Script Validates

### 1. Enterprise Model Gateway (`demo_gateway.py` + `mock_gateway.py`)

Runs a local simulated Enterprise Model Gateway on `127.0.0.1` and drives the real `antigravity acp --process-per-session` binary over JSON-RPC 2.0 stdio:

* **Scenario 1 — ACP In-Band `_meta.gateway` (`genai` protocol):**
  * Enables opt-in gateway auth (`AGY_ACP_ENABLE_GATEWAY_AUTH=1`) and advertises `clientCapabilities.auth._meta.gateway: true`.
  * Calls `authenticate(methodId="gateway", _meta={"gateway": {"baseUrl": ..., "headers": {...}}})`.
  * Verifies `POST /v1beta/models/...:streamGenerateContent?alt=sse`, `Authorization: Bearer ...`, custom headers (`X-Cost-Center`, `Sso-Email`), and `User-Agent` enterprise billing attribution (`auth_method=gateway`).
* **Scenario 2 — Zero-Touch Enterprise Env Config (`openai` protocol):**
  * Configures `AGY_LLM_GATEWAY_URL`, `AGY_LLM_GATEWAY_API_KEY`, `AGY_LLM_GATEWAY_WIRE_PROTOCOL=openai`, `AGY_LLM_GATEWAY_HEADERS`, and `AGY_LLM_GATEWAY_MODELS`.
  * Calls `session/new` + `session/prompt` with zero interactive login.
  * Verifies `POST /v1/chat/completions`, `Authorization: Bearer ...`, custom headers, and streaming response.

You can also run the mock gateway standalone (for testing inside JetBrains, Zed, or custom IDEs):

```bash
python3 mock_gateway.py --port 18080 --bearer demo-enterprise-gateway-token
```

### 2. Native ACP WIF Authentication (`demo_wif.py`)

* **Automated Mode (`python3 demo_wif.py`):**
  * Calls ACP `initialize` → verifies unified `oauth-personal` (*"Continue with Google"*) is advertised.
  * Calls ACP `authenticate(methodId="oauth-personal")` → captures the live embedded Hub onboarding URL (`http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`) served directly by `antigravity acp`.
  * Fetches the onboarding page, extracts the CSRF token, calls `GetAuthStatus` / `HasAuthToken`, and invokes `Login` with `isGcpTos=true`, `enableBusinessLogin=true`, and `wifLoginInfo.providerName`.
  * Verifies `antigravity` natively generates a valid Google Cloud WIF authorization URL (`https://auth.cloud.google/authorize`) with PKCE (`S256`), the exact `workforcePools` provider, and a loopback callback (`http://localhost:<port>/auth/callback`), then cleanly cancels via `CancelLogin`.

* **Interactive Real-WIF Mode (`python3 demo_wif.py --interactive`):**
  ```bash
  python3 demo_wif.py --interactive \
    --wif-provider "locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>"
  ```
  1. Opens the live embedded Hub onboarding URL (`http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`) — if running on a remote host, SSH port-forward the printed localhost port (and the loopback callback port shown in URL #2).
  2. Click **"Use business account"** *(do not click the web page's "Continue with Google" button)*, expand **"Use advanced SSO config"**, paste your WIF provider resource name, and sign in via your IdP (Okta / Microsoft Entra ID). If the browser pops up an **"Open Antigravity?"** dialog at the end of IdP login, ignore/cancel it and return to the previous `http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1` tab.
  3. Select your **Gemini Enterprise** license / GCP project on the onboarding page.
  4. The script automatically runs a live `session/new` + `session/prompt` over ACP once sign-in completes.

### 3. Mid-Turn Steering & Session Forking (`demo_steer_and_fork.py`)

* **Offline / Mock Gateway Mode (`python3 demo_steer_and_fork.py`):**
  * Verifies `initialize` advertises `sessionCapabilities.fork`.
  * **Mid-turn `steer`:** Sends `session/prompt` #1 while the mock gateway holds the turn open, then sends a concurrent `session/prompt` #2 on the same `sessionId`; verifies prompt #1 is superseded with `stopReason: "end_turn"` and prompt #2 takes over and completes the live cascade with the steered input.
  * **Whole-conversation `session/fork`:** Branches from the end of a 2-turn session (`ALPHA=111`, `BETA=222`) into a new `sessionId` and verifies the fork inherits both turns.
  * **Per-turn `session/fork` (`_meta.jetbrains.air.fork`):** Branches right after Turn 1 using the `messageId` emitted on `agent_message_chunk`, and verifies the fork inherits `ALPHA=111` while excluding `BETA=222`.
  * **Negative check:** Verifies an unknown `messageId` is rejected with JSON-RPC `-32602` (Invalid Params).
* **Real Account Mode (`python3 demo_steer_and_fork.py --real-auth --bin /path/to/antigravity`):**
  * Runs the same steer and fork checks against your already-authenticated local Antigravity account (WIF / Gemini Enterprise / Google).

---

## Prerequisites for Real End-to-End WIF Testing

Because `antigravity` sends WIF authorization to Google's production `https://auth.cloud.google/authorize` and `https://sts.googleapis.com/v1/oauthtoken` endpoints (and checks Gemini Enterprise seats against Google's licensing backend), full token exchange requires a real Workforce Identity Pool:

1. **Google Cloud Workforce Identity Pool & Provider** configured with your IdP (Okta or Microsoft Entra ID via OIDC or SAML 2.0), producing a resource name:
   ```text
   locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>
   ```
2. **Gemini Enterprise license** assigned to the federated user/group on a Google Cloud project.
3. **Browser access** on the machine running `antigravity acp` (or SSH port forwarding for localhost callback ports).
