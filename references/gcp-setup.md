# Google Cloud / Vertex AI / ADC Setup & Troubleshooting

This tool consumes **Google Cloud Vertex AI** quota via local **Application Default Credentials (ADC)** instead of static AI Studio API keys.

## Prerequisites

1. **Python 3.10+** and **Google Cloud CLI (`gcloud`)** on `PATH`:
   * Install guide: https://docs.cloud.google.com/sdk/docs/install
2. **Target Google Cloud Project** requirements:
   * Linked to an active **Billing Account** (must be linked in Google Cloud Console).
   * Enabled **Vertex AI API** (`aiplatform.googleapis.com`).
   * Calling user granted `aiplatform.endpoints.predict` permission (usually `roles/aiplatform.user`).
     Reference: https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/projects.locations.endpoints/generateContent#iam-permissions

## Step-by-Step Setup

### 1. CLI Login (Only Needed for Project/Billing/API Inspection)

```bash
gcloud auth login
gcloud projects list --format="table(projectId,name)"
```

Verify billing and Vertex AI API (replace `YOUR_PROJECT_ID`):

```bash
gcloud billing projects describe YOUR_PROJECT_ID --format="value(billingEnabled)"
gcloud services list --enabled --project=YOUR_PROJECT_ID \
  --filter="config.name=aiplatform.googleapis.com" --format="value(config.name)"
```

Enable Vertex AI API if not yet enabled:

```bash
gcloud services enable aiplatform.googleapis.com --project=YOUR_PROJECT_ID
```

### 2. ADC Login (Required for Script Image Generation)

```bash
gcloud auth application-default login
```

> **Common Pitfall — Two Separate Logins**:
> `gcloud auth login` authenticates the `gcloud` CLI itself.
> `gcloud auth application-default login` configures local **ADC** credentials used by scripts/SDKs.
> This tool fetches a short-lived token at runtime via `gcloud auth application-default print-access-token --quiet` and never writes tokens to disk.

### 3. Fixing HTTP 403 Quota Project Errors

If Vertex AI returns a `403` mentioning a missing **quota project** (common when `gcloud auth application-default login` was run before setting a default project):

```bash
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

Or pass `--quota-project YOUR_PROJECT_ID` (which sends the `x-goog-user-project` header on the request without redirect leakage), or save it once:

```bash
nb3 config set --project YOUR_PROJECT_ID --quota-project YOUR_PROJECT_ID
```

## Automated Diagnostics

Run the built-in preflight checker:

```bash
nb3 doctor --project YOUR_PROJECT_ID
# Or auto-enable aiplatform.googleapis.com if disabled:
nb3 doctor --project YOUR_PROJECT_ID --fix
```
