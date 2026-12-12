# From-Scratch Guide: Setting Up Antigravity ACP (`1.5.29+`) in Zed

This guide walks through installing and configuring **Google Antigravity ACP (`1.5.29+`)** in **Zed** from scratch, including **Gemini Enterprise with WIF (BYOID)**, standard Google sign-in, and **Enterprise Model Gateway**.

---

## Prerequisites

* **Zed** installed on macOS, Linux, or Windows (latest stable release).
* A local web browser on the same machine (required for interactive WIF / Google OAuth sign-in).
* If using **Gemini Enterprise + WIF**:
  * Your organization's GCP Workforce Identity Provider resource name:
    `locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>`
  * A **Gemini Enterprise** license assigned to your federated account on a GCP project.
* Ensure no conflicting environment variables (`AGY_LLM_GATEWAY_URL`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`) are exported in your shell unless you specifically want Gateway or API-key mode.

---

## Step 1: Install Antigravity ACP (`1.5.29+`) in Zed

Choose **either** Method A (built-in registry) or Method B (manual pinned binary).

### Method A: Install from Zed's Built-In ACP Registry (Recommended)

1. Open Zed and open the **Agent Panel** (`Cmd+?` on macOS, `Ctrl+?` on Linux/Windows).
2. Click the agent selector dropdown and choose **Install from ACP Registry** (or open External Agents settings).
3. Search for **Google Antigravity** (`antigravity-acp`) and install/update it.
4. Verify the installed version is **`1.5.29` or newer** (see [Step 3](#step-3-verify-installation--features)).
   * *If you previously installed `1.5.2` or earlier (legacy Python `.par`), remove and reinstall it so Zed pulls `1.5.29+`.*

### Method B: Manual Binary Setup via `~/.config/zed/settings.json`

Use this if you want to pin a specific version, verify checksums manually, or pass custom environment variables.

1. Download and extract the latest `antigravity-acp` binary from the [GitHub ACP Registry](https://github.com/agentclientprotocol/registry/blob/main/antigravity-acp/agent.json):

   **macOS (Apple Silicon):**
   ```bash
   mkdir -p ~/antigravity-acp && cd ~/antigravity-acp
   curl -fsSL -o cli.tar.gz \
     "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.29-4984632496750592/darwin-arm/cli_mac_arm64.tar.gz"
   tar -xzf cli.tar.gz && rm -f cli.tar.gz && chmod +x ./antigravity
   ./antigravity --version
   ```

   **macOS (Intel):** replace URL path with `darwin-x64/cli_mac_x64.tar.gz`.  
   **Linux (x86_64):** replace URL path with `linux-x64/cli_linux_x64.tar.gz`.  
   **Linux (ARM64):** replace URL path with `linux-arm/cli_linux_arm64.tar.gz`.

   *(Or simply run `bash download_acp.sh` from this repo to auto-detect your OS/arch and verify the SHA-256 checksum.)*

2. Open Zed's settings (`Cmd+,` → JSON, or edit `~/.config/zed/settings.json`) and add an `agent_servers` entry:

   ```json
   {
     "agent_servers": {
       "Google Antigravity": {
         "command": "/Users/<YOUR_USER>/antigravity-acp/antigravity",
         "args": ["acp", "--process-per-session"]
       }
     }
   }
   ```

   *(Replace `/Users/<YOUR_USER>/...` with the absolute path to your unpacked `antigravity` binary.)*

---

## Step 2: Authenticate in Zed

Pick the authentication path that matches your deployment:

### Path 1: Gemini Enterprise via WIF / BYOID (Okta, Microsoft Entra ID, etc.)

1. In Zed's **Agent Panel**, select **Google Antigravity** and start a new thread.
2. When Zed prompts for authentication, click **"Continue with Google"**.
   * *Note: Starting in `1.5.29`, personal Google, Gemini Enterprise, and WIF are all unified under the `"Continue with Google"` (`oauth-personal`) entry in Zed.*
3. Your browser automatically opens Antigravity's local onboarding page (`http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`).
4. **Important:** On the popped-up web page, click **"Use business account"** — **do NOT click the web page's "Continue with Google" button** (that button is for personal Google accounts).
5. Expand **"Use advanced SSO config"** and paste your organization's WIF provider resource name:
   ```text
   locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>
   ```
6. Submit → your browser redirects through `https://auth.cloud.google/authorize` to your corporate IdP (Okta / Entra ID). Complete SSO and MFA.
   > **Note:** At the end of the browser sign-in redirect, your browser may show a dialog asking **"Open Antigravity?"** — **ignore/cancel that dialog** and switch back to the previous local onboarding tab (`http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`), where control automatically returns to finish license selection.
7. Back on the local onboarding page, select your **Gemini Enterprise** license / GCP project & region (`global`, `us`, or `eu`) and accept the Terms of Service.
8. Switch back to Zed — authentication completes automatically! Future Zed sessions will reuse your WIF session silently.

> **Enterprise IT Tip (MDM Lock):** Organizations can deploy `admin_settings.json` with `authControls.wifProvider` (and optional `gcpProjectId`, `gcpLocation`, `licenseType: "enterprise"`) so personal login is blocked and WIF is enforced automatically. See [GUIDE_WIF.md](./GUIDE_WIF.md).

---

### Path 2: Standard Google / Gemini Enterprise Account (Non-WIF)

1. In Zed's **Agent Panel**, click **"Continue with Google"**.
2. On the local onboarding web page:
   * For a **personal Google account**: click **"Continue with Google"**.
   * For a **Google Workspace Gemini Enterprise account**: click **"Use business account"**, sign in with your corporate Google account, and select your Gemini Enterprise license/project.
3. Return to Zed once the page confirms sign-in is complete.

---

### Path 3: Enterprise Model Gateway (`AGY_LLM_GATEWAY_*`)

If your organization routes inference through an internal Enterprise Model Gateway (no Google/WIF login needed), add the `env` block in `~/.config/zed/settings.json`:

```json
{
  "agent_servers": {
    "Google Antigravity (Gateway)": {
      "command": "/Users/<YOUR_USER>/antigravity-acp/antigravity",
      "args": ["acp", "--process-per-session"],
      "env": {
        "AGY_LLM_GATEWAY_URL": "https://gateway.corp.example.com",
        "AGY_LLM_GATEWAY_API_KEY": "<YOUR_GATEWAY_TOKEN>",
        "AGY_LLM_GATEWAY_WIRE_PROTOCOL": "genai",
        "AGY_LLM_GATEWAY_HEADERS": "X-Cost-Center: eng-001, Sso-Email: alice@corp.example.com"
      }
    }
  }
}
```

* Set `"AGY_LLM_GATEWAY_WIRE_PROTOCOL": "openai"` if your gateway speaks OpenAI Chat Completions (`/v1/chat/completions`).
* For full options (custom CA certs, mTLS, model lists, MDM `admin_settings.json`), see [GUIDE_GATEWAY_ENV.md](./GUIDE_GATEWAY_ENV.md).

---

## Step 3: Verify Installation & Features

1. **Send a test prompt** in Zed's Agent Panel (e.g., *"Explain what the current file does in one sentence."*).
2. **Test slash commands:** Type `/` in the chat composer to verify available skills and `/compact` appear.
3. **Check ACP Logs & Version:**
   * Open Zed's Command Palette (`Cmd+Shift+P` / `Ctrl+Shift+P`) and run **`dev: open acp logs`** (or search **`ACP logs`**).
   * Confirm the `initialize` response shows `"version": "1.5.29"` (or newer).

---

## Step 4: Troubleshooting & Forcing Re-Login

### Interrupted Login / Stuck on "Authentication required"

If you closed the browser tab early, made a typo in the WIF provider, or want to switch accounts:

```bash
# 1. Stop any lingering antigravity acp process holding the interrupted session
pkill -f "antigravity acp" || true

# 2. Clear cached credentials and ACP auth/onboarding state
# macOS Keychain (ignore "item not found" if absent)
security delete-generic-password -s "gemini" -a "antigravity" 2>/dev/null || true

# Token & cache files (macOS / Linux)
rm -f ~/.gemini/antigravity/antigravity-oauth-token \
      ~/.gemini/antigravity/cache/acp-auth-state.json \
      ~/.gemini/antigravity/cli/cache/onboarding.json
```

Then restart Zed, open a new Agent thread with **Google Antigravity**, and click **"Continue with Google"** again.

### Common Issues

| Symptom | Cause & Fix |
| :--- | :--- |
| **No "Use advanced SSO config" option** | You clicked the web page's **"Continue with Google"** button instead of **"Use business account"**. Go back and click **"Use business account"** first. |
| **Browser didn't open automatically** | Open Command Palette → **`dev: open acp logs`**, find `http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`, and open it manually in Chrome. |
| **Zed still runs legacy `1.5.2`** | Check `dev: open acp logs` for `agentInfo.version`. Remove the old ACP Registry install in Zed or switch to Method B above. |
| **Auth prompt never appears / routes to wrong endpoint** | Check your shell or Zed `env` for leftover `AGY_LLM_GATEWAY_URL`, `GEMINI_API_KEY`, or MDM `/etc/antigravity/admin_settings.json` (macOS: `/Library/Application Support/Antigravity/admin_settings.json`). |
