---
name: nano-banana-vertex
description: >-
  Generate PNG images using Google Cloud Vertex AI Nano Banana 3 (`gemini-nano-banana-3`)
  via local `gcloud` Application Default Credentials (ADC) quota without API keys.
  Use when the user asks to generate posters, illustrations, or PNG images using their
  Google Cloud / Vertex AI credits, or needs to diagnose `gcloud` / ADC / billing / API
  readiness for Nano Banana 3 image generation.
---

# Nano Banana 3 (Vertex AI / ADC) Image Generation

Use the bundled zero-dependency CLI script [nano_banana_3.py](./scripts/nano_banana_3.py) (or the installed `nb3` command if available on `PATH`) to run environment diagnostics and generate PNG images via Vertex AI.

## Standard Workflow

### 1. Run Preflight Check (First-Time Use or On Auth/Permission Errors)

```bash
python3 ./scripts/nano_banana_3.py doctor --json
```

* If `--project` is not yet saved or set in `gcloud`, pass `--project YOUR_PROJECT_ID`.
* To auto-enable `aiplatform.googleapis.com` when disabled, add `--fix`.
* If any check fails with billing, IAM (`roles/aiplatform.user`), ADC login, or `quota_project` errors, read [GCP Setup & Troubleshooting](./references/gcp-setup.md) and provide the user with the exact remediation command. Never ask the user to paste credentials or service account keys.

### 2. Optional: Save Default Project (Avoid Repeating `--project`)

```bash
python3 ./scripts/nano_banana_3.py config set --project YOUR_PROJECT_ID
```

Resolution order for `--project`: CLI flag > `NB3_PROJECT` > `GOOGLE_CLOUD_PROJECT` > saved config > `gcloud config get-value project`.

### 3. Dry-Run Validation (Optional Before Paid Generation)

Verify endpoint, payload, and prompt encoding locally without authenticating or calling the API:

```bash
python3 ./scripts/nano_banana_3.py gen \
  --project YOUR_PROJECT_ID \
  --prompt "A vertical poster..." \
  --size 864x1152 \
  --out ./output.png \
  --dry-run
```

### 4. Generate a PNG Image

Short prompt:

```bash
python3 ./scripts/nano_banana_3.py gen \
  --prompt "生成一张竖版文化市集海报，暖白纸底，深蓝和砖红双色，标题写‘周末旧物市集’。" \
  --size 3:4 \
  --out ./market.png
```

Long or multi-line prompt (recommended via UTF-8 file):

```bash
python3 ./scripts/nano_banana_3.py gen \
  --prompt-file ./prompt.txt \
  --size 864x1152 \
  --out ./poster.png
```

* **Verified sizes / presets**: `864x1152` (`3:4`, default), `1152x864` (`4:3`), `1280x720` (`16:9`), or explicit `WIDTHxHEIGHT`.
* **No-clobber protection**: `--out` must be a new `.png` path; existing files or symlinks cause exit code `5`. Pass `--auto-rename` only when sequential suffixing (`poster-2.png`) is desired.
* **Quota project override**: If Vertex AI returns HTTP 403 mentioning quota project, pass `--quota-project YOUR_PROJECT_ID` (or run `gcloud auth application-default set-quota-project YOUR_PROJECT_ID`).

## Exit Codes for Automated Handling

| Code | Meaning | Recommended Agent Action |
| :--- | :--- | :--- |
| `0` | Success | Parse JSON stdout (`file`, `actual_size`, `elapsed_seconds`, `usage`) and report to user. |
| `2` | Invalid arguments or missing project/prompt | Fix flags or ask user for `--project` / prompt. |
| `3` | `gcloud` missing or ADC token unavailable | Instruct user to install `gcloud` or run `gcloud auth application-default login`. |
| `4` | Billing/API/IAM/quota-project preflight or HTTP 403 error | Run `doctor --json` and consult [references/gcp-setup.md](./references/gcp-setup.md). |
| `5` | Target `--out` file already exists | Choose a new filename or pass `--auto-rename`. |
| `6` | Network / HTTP 429 / 5xx / invalid PNG payload | Warn user to check usage before retrying; inspect stderr. |
