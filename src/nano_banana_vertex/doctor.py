"""Preflight environment diagnostics (`nb3 doctor`) for GCP / Vertex AI / ADC."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .auth import (
    find_gcloud,
    get_adc_access_token,
    get_gcloud_default_project,
    inspect_adc_metadata,
    run_gcloud,
)
from .config import load_saved_config, resolve_project, resolve_quota_project
from .errors import AuthError, EXIT_AUTH, EXIT_OK, EXIT_PREFLIGHT


@dataclass
class CheckResult:
    name: str
    status: str  # "ok" | "warn" | "fail"
    detail: str
    hint: str | None = None


def run_doctor(
    *,
    project_arg: str | None = None,
    quota_project_arg: str | None = None,
    fix: bool = False,
) -> tuple[dict[str, Any], int]:
    checks: list[CheckResult] = []
    saved = load_saved_config()

    # 1. gcloud CLI presence
    gcloud_path = find_gcloud()
    if gcloud_path:
        checks.append(CheckResult("gcloud_cli", "ok", f"Found gcloud at {gcloud_path}"))
    else:
        checks.append(
            CheckResult(
                "gcloud_cli",
                "fail",
                "gcloud not found on PATH",
                hint="Install Google Cloud CLI: https://docs.cloud.google.com/sdk/docs/install",
            )
        )

    # 2. Project ID resolution
    project_id, project_source = resolve_project(
        project_arg,
        saved=saved,
        gcloud_lookup=get_gcloud_default_project if gcloud_path else None,
    )
    if project_id:
        checks.append(CheckResult("project_id", "ok", f"{project_id} ({project_source})"))
    else:
        checks.append(
            CheckResult(
                "project_id",
                "fail",
                "No Google Cloud project ID resolved",
                hint=(
                    "Pass --project YOUR_PROJECT_ID, run `nb3 config set --project YOUR_PROJECT_ID`, "
                    "or run `gcloud config set project YOUR_PROJECT_ID`"
                ),
            )
        )

    quota_project, quota_source = resolve_quota_project(quota_project_arg, saved=saved)

    # 3. gcloud CLI account (informational — separate from ADC)
    cli_account_ready = False
    if gcloud_path:
        res = run_gcloud(["auth", "list", "--filter=status:ACTIVE", "--format=value(account)", "--quiet"], timeout=20)
        account = res.stdout.strip().splitlines()[0] if res.returncode == 0 and res.stdout.strip() else ""
        if account:
            cli_account_ready = True
            checks.append(CheckResult("gcloud_cli_auth", "ok", f"Active CLI account: {account}"))
        else:
            checks.append(
                CheckResult(
                    "gcloud_cli_auth",
                    "warn",
                    "No active gcloud CLI account (note: generation uses ADC, not CLI login)",
                    hint="Run `gcloud auth login` if you want `nb3 doctor` to inspect billing and enabled APIs.",
                )
            )

    # 4. ADC token retrieval (never outputs the token itself)
    adc_ok = False
    if gcloud_path:
        try:
            get_adc_access_token()
            adc_ok = True
            checks.append(CheckResult("adc_token", "ok", "ADC access token obtained successfully"))
        except AuthError as exc:
            checks.append(CheckResult("adc_token", "fail", exc.message, hint=exc.hint))

    # 5. ADC quota project metadata
    adc_meta = inspect_adc_metadata()
    effective_quota = quota_project or adc_meta.get("quota_project_id")
    if effective_quota:
        source_note = quota_source if quota_project else f"adc:{adc_meta['path']}"
        checks.append(CheckResult("quota_project", "ok", f"{effective_quota} ({source_note})"))
    elif adc_meta.get("type") == "authorized_user":
        target_proj = project_id or "YOUR_PROJECT_ID"
        checks.append(
            CheckResult(
                "quota_project",
                "warn",
                "User ADC file has no quota_project_id set (may trigger HTTP 403 on Vertex AI)",
                hint=(
                    f"Run `gcloud auth application-default set-quota-project {target_proj}` "
                    f"or pass `--quota-project {target_proj}`"
                ),
            )
        )
    else:
        checks.append(CheckResult("quota_project", "ok", "No explicit quota_project override required"))

    # 6 & 7. Billing and Vertex AI API (requires gcloud + project_id)
    if gcloud_path and project_id:
        if not cli_account_ready:
            checks.append(
                CheckResult(
                    "billing_enabled",
                    "warn",
                    "Skipped billing check (requires active `gcloud auth login`)",
                    hint="Run `gcloud auth login` or verify billing is linked in Google Cloud Console.",
                )
            )
            checks.append(
                CheckResult(
                    "vertex_ai_api",
                    "warn",
                    "Skipped aiplatform.googleapis.com check (requires active `gcloud auth login`)",
                    hint=f"Run `gcloud auth login` or verify aiplatform.googleapis.com is enabled on {project_id}.",
                )
            )
        else:
            # 6. Billing status
            bill = run_gcloud(
                ["billing", "projects", "describe", project_id, "--format=value(billingEnabled)", "--quiet"],
                timeout=30,
            )
            bill_val = bill.stdout.strip()
            if bill.returncode == 0 and bill_val == "True":
                checks.append(CheckResult("billing_enabled", "ok", f"Billing enabled for {project_id}"))
            elif bill.returncode == 0 and bill_val == "False":
                checks.append(
                    CheckResult(
                        "billing_enabled",
                        "fail",
                        f"Billing is NOT enabled for {project_id}",
                        hint="Link a billing account to this project in Google Cloud Console.",
                    )
                )
            else:
                err_tail = (bill.stderr.strip().splitlines() or ["permission or billing API error"])[-1]
                checks.append(
                    CheckResult(
                        "billing_enabled",
                        "warn",
                        f"Could not verify billing via CLI ({err_tail})",
                        hint="Confirm in Google Cloud Console that a billing account is linked.",
                    )
                )

            # 7. Vertex AI API status
            svc = run_gcloud(
                [
                    "services",
                    "list",
                    "--enabled",
                    f"--project={project_id}",
                    "--filter=config.name=aiplatform.googleapis.com",
                    "--format=value(config.name)",
                    "--quiet",
                ],
                timeout=30,
            )
            if svc.returncode == 0 and "aiplatform.googleapis.com" in svc.stdout:
                checks.append(CheckResult("vertex_ai_api", "ok", "aiplatform.googleapis.com is enabled"))
            elif svc.returncode == 0:
                if fix:
                    enable = run_gcloud(
                        ["services", "enable", "aiplatform.googleapis.com", f"--project={project_id}", "--quiet"],
                        timeout=120,
                    )
                    if enable.returncode == 0:
                        checks.append(
                            CheckResult(
                                "vertex_ai_api",
                                "ok",
                                f"Enabled aiplatform.googleapis.com on {project_id} via --fix",
                            )
                        )
                    else:
                        err_tail = (enable.stderr.strip().splitlines() or ["enable failed"])[-1]
                        checks.append(
                            CheckResult(
                                "vertex_ai_api",
                                "fail",
                                f"Failed to enable aiplatform.googleapis.com: {err_tail}",
                                hint=f"Run manually: gcloud services enable aiplatform.googleapis.com --project={project_id}",
                            )
                        )
                else:
                    checks.append(
                        CheckResult(
                            "vertex_ai_api",
                            "fail",
                            f"aiplatform.googleapis.com is NOT enabled on {project_id}",
                            hint=(
                                f"Run `nb3 doctor --project {project_id} --fix` or "
                                f"`gcloud services enable aiplatform.googleapis.com --project={project_id}`"
                            ),
                        )
                    )
            else:
                err_tail = (svc.stderr.strip().splitlines() or ["service query failed"])[-1]
                checks.append(
                    CheckResult(
                        "vertex_ai_api",
                        "warn",
                        f"Could not verify aiplatform.googleapis.com ({err_tail})",
                        hint=f"Ensure aiplatform.googleapis.com is enabled on {project_id}.",
                    )
                )

    failed = [c for c in checks if c.status == "fail"]
    report = {
        "ok": len(failed) == 0,
        "project": project_id,
        "quota_project": effective_quota,
        "checks": [asdict(c) for c in checks],
    }

    if not failed:
        exit_code = EXIT_OK
    elif any(c.name in ("gcloud_cli", "adc_token") for c in failed):
        exit_code = EXIT_AUTH
    else:
        exit_code = EXIT_PREFLIGHT

    return report, exit_code


def format_doctor_report(report: dict[str, Any]) -> str:
    icons = {"ok": "[OK]  ", "warn": "[WARN]", "fail": "[FAIL]"}
    lines = ["Nano Banana 3 (Vertex AI / ADC) Doctor Report", "-" * 45]
    for item in report["checks"]:
        prefix = icons.get(item["status"], "[????]")
        lines.append(f"{prefix} {item['name']}: {item['detail']}")
        if item.get("hint"):
            lines.append(f"       -> {item['hint']}")
    lines.append("-" * 45)
    summary = "READY: environment looks good." if report["ok"] else "NOT READY: fix the [FAIL] item(s) above."
    lines.append(summary)
    return "\n".join(lines)
