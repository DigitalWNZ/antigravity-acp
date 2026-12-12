# Guide 3: Gemini Enterprise Subscription via Antigravity ACP (`1.5.29+`) + WIF (BYOID)

## Overview

Starting with **`antigravity-acp` `1.5.29`** in the [GitHub ACP Registry](https://github.com/agentclientprotocol/registry/blob/main/antigravity-acp/agent.json), Antigravity ACP natively supports **Workforce Identity Federation (WIF / BYOID)** for **Gemini Enterprise** subscriptions — without requiring a separate CLI pre-login step.

> **Important protocol change in `1.5.29`:**
> The legacy `oauth-business` auth method has been unified into **`oauth-personal` ("Continue with Google")**. Calling `authenticate(methodId="oauth-personal")` launches Antigravity's embedded Hub sign-in page in the browser, which handles personal Google accounts, standard Gemini Enterprise Google accounts, **and** WIF/BYOID enterprise SSO + license selection.

---

## Prerequisites (One-Time Admin Setup)

Before developers can sign in with WIF and consume Gemini Enterprise seats:

1. **Create a GCP Workforce Identity Pool & Provider** (requires GCP Organization Admin):
   * Connect your corporate Identity Provider (e.g., **Okta** or **Microsoft Entra ID**) using OIDC or SAML 2.0.
   * Record the provider resource name:
     ```text
     locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>
     ```
2. **Provision Gemini Enterprise Licenses:**
   * Assign **Gemini Enterprise** seats to the federated workforce identities/groups on the target GCP project and location (`global`, `us`, or `eu`).
3. **Clean Environment (No Gateway / API Key Conflicts):**
   * Ensure `AGY_LLM_GATEWAY_URL`, `GEMINI_API_KEY`, and `GOOGLE_API_KEY` are **unset**, and MDM `admin_settings.json` does not set `gateway.enabled: true`.

---

## Step-by-Step: Using WIF with Antigravity ACP (`1.5.29+`)

### Option A: From an ACP-Compatible IDE (JetBrains, Zed, Xcode, or Custom Internal IDE)

1. **Install or update `antigravity-acp` to `1.5.29+`** from the ACP Registry (`./antigravity acp --process-per-session`).
2. **Trigger Sign-In:**
   * In JetBrains / Zed: Click **"Continue with Google"** when prompted to authenticate.
   * In a custom internal IDE: Call ACP `initialize`, then call `authenticate`:
     ```json
     {
       "jsonrpc": "2.0",
       "id": 2,
       "method": "authenticate",
       "params": {
         "methodId": "oauth-personal"
       }
     }
     ```
3. **Complete WIF Sign-In in Browser:**
   * `antigravity acp` starts a temporary localhost onboarding server (`http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`) and opens your default browser.
   * On the sign-in web page, click **"Use business account"** *(do **not** click the web page's "Continue with Google" button, which is for personal Google accounts)*.
   * Expand **"Use advanced SSO config"** and paste your WIF provider resource name:
     ```text
     locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>
     ```
   * Submit → your browser redirects to `https://auth.cloud.google/authorize` and then your corporate IdP (Okta / Entra ID). Complete SSO + MFA.
   * > **Note:** At the end of the browser sign-in redirect, your browser may pop up a dialog asking **"Open Antigravity?"** — **ignore/cancel it** and return to the previous local onboarding tab (`http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1`), where control automatically resumes.
4. **Select Gemini Enterprise License:**
   * After returning to the onboarding page, select your **Gemini Enterprise** subscription (project + location) and confirm Terms of Service.
   * The ACP `authenticate` call automatically completes, and the WIF session + license selection are persisted locally (OS keychain or file fallback).
5. **Subsequent Sessions (Silent Reuse):**
   * Future `session/new` and `session/prompt` calls reuse the stored WIF session silently with no browser prompt.

---

### Option B: Optional MDM Policy Lock (`admin_settings.json`)

Enterprise IT admins can pre-configure and enforce WIF via MDM `admin_settings.json` so developers cannot sign in with personal `@gmail.com` accounts and don't have to remember the WIF provider string:

* **Linux:** `/etc/antigravity/admin_settings.json`
* **macOS:** `/Library/Application Support/Antigravity/admin_settings.json`
* **Windows:** `%ProgramData%\Antigravity\admin_settings.json`

```json
{
  "authControls": {
    "disableConsumerLogin": true,
    "wifProvider": "locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>",
    "gcpProjectId": "<LICENSED_GCP_PROJECT_ID>",
    "gcpLocation": "global",
    "licenseType": "enterprise"
  }
}
```

* Setting `wifProvider` automatically disables personal Google login and locks onboarding to that WIF pool/provider.
* `gcpProjectId`, `gcpLocation`, and `licenseType` must be specified together if pinning the project/license.

---

## Testing & Verification

### 1. Automated Headless Smoke Check (No Real IdP Needed)

Verifies `1.5.29` launches the embedded Hub onboarding server, accepts the WIF `Login` RPC, and generates a valid `https://auth.cloud.google/authorize` URL with PKCE (`S256`) and loopback callback:

```bash
python3 demo_wif.py \
  --wif-provider "locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>"
```

### 2. Full Interactive End-to-End Test (Real WIF + Live Gemini Enterprise Prompt)

```bash
python3 demo_wif.py --interactive \
  --wif-provider "locations/global/workforcePools/<POOL_ID>/providers/<PROVIDER_ID>"
```

1. Open the printed `http://127.0.0.1:<port>/onboarding?login=true&acpOnboarding=1` URL in your browser.
2. Click **"Use business account"** *(not the web page's "Continue with Google" button)*, expand **"Use advanced SSO config"**, enter the WIF provider, complete IdP login, and select your Gemini Enterprise license.
3. Once sign-in finishes, the script automatically runs `session/new` + `session/prompt` and prints the live Gemini Enterprise response.

---

## Notes & Troubleshooting

* **Remote / SSH Environments:** Native Hub WIF sign-in requires a local browser that can reach `127.0.0.1` / `localhost` for both the onboarding page and the OAuth loopback callback (`/auth/callback`). Run `antigravity acp` on a local workstation with a browser (or SSH port-forward the printed localhost ports when testing remotely with `demo_wif.py --interactive`).
* **Switching Accounts / Logging Out:** Call ACP `logout` (or delete the stored CLI credential / run `antigravity /logout`) to clear the cached WIF session and re-trigger onboarding.
* **Enterprise Gateway vs. WIF:** These are mutually exclusive — Gateway routes through a customer proxy using a gateway token, while WIF authenticates developers directly to Google Cloud under a Gemini Enterprise subscription.
