"""Google Cloud CLI and Application Default Credentials (ADC) helpers."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .errors import AuthError


def find_gcloud() -> str | None:
    return shutil.which("gcloud")


def run_gcloud(args: list[str], *, timeout: int = 45) -> subprocess.CompletedProcess[str]:
    gcloud = find_gcloud()
    if gcloud is None:
        raise AuthError(
            "Google Cloud CLI (gcloud) not found on PATH.",
            hint="Install Google Cloud CLI: https://docs.cloud.google.com/sdk/docs/install",
        )
    try:
        return subprocess.run(
            [gcloud, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise AuthError(
            f"gcloud command timed out after {timeout}s: gcloud {' '.join(args)}",
            hint="Check your network connection or re-run gcloud auth application-default login.",
        ) from None


def get_adc_access_token() -> str:
    """Retrieve a short-lived OAuth2 access token from local ADC without storing secrets."""
    result = run_gcloud(["auth", "application-default", "print-access-token", "--quiet"], timeout=45)
    token = result.stdout.strip()
    if result.returncode != 0 or not token or any(ch.isspace() for ch in token):
        raise AuthError(
            "Could not get an ADC access token.",
            hint="Run: gcloud auth application-default login",
        )
    return token


def get_gcloud_default_project() -> str | None:
    if find_gcloud() is None:
        return None
    try:
        result = run_gcloud(["config", "get-value", "project", "--quiet"], timeout=15)
    except AuthError:
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    if not value or value == "(unset)":
        return None
    return value


def get_adc_file_path() -> Path:
    explicit = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "gcloud" / "application_default_credentials.json"
    return Path.home() / ".config" / "gcloud" / "application_default_credentials.json"


def inspect_adc_metadata() -> dict[str, Any]:
    """Read non-secret metadata (type, quota_project_id) from local ADC file if present."""
    path = get_adc_file_path()
    info: dict[str, Any] = {
        "path": str(path),
        "exists": path.is_file(),
        "type": None,
        "quota_project_id": None,
    }
    if not path.is_file():
        return info
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return info
    if isinstance(data, dict):
        info["type"] = data.get("type")
        info["quota_project_id"] = data.get("quota_project_id")
    return info
