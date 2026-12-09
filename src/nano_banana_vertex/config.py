"""Configuration loading, validation, and cascading resolution."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable

from . import DEFAULT_LOCATION, DEFAULT_MODEL, DEFAULT_SIZE
from .errors import UsageError

PROJECT_ID_RE = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
SIZE_RE = re.compile(r"[1-9][0-9]{1,3}x[1-9][0-9]{1,3}")
LOCATION_RE = re.compile(r"global|[a-z]+-[a-z]+[0-9]+")
MODEL_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,63}")

SIZE_PRESETS: dict[str, str] = {
    "3:4": "864x1152",
    "4:3": "1152x864",
    "16:9": "1280x720",
}


def validate_project_id(value: str, flag_name: str = "--project") -> str:
    cleaned = value.strip()
    if not PROJECT_ID_RE.fullmatch(cleaned):
        raise UsageError(
            f"{flag_name} must be a valid Google Cloud project ID (e.g. my-image-project), got: {value!r}"
        )
    return cleaned


def normalize_size(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned in SIZE_PRESETS:
        return SIZE_PRESETS[cleaned]
    if not SIZE_RE.fullmatch(cleaned):
        presets = ", ".join(f"{k} ({v})" for k, v in SIZE_PRESETS.items())
        raise UsageError(
            f"--size must be WIDTHxHEIGHT (e.g. 864x1152) or a preset ({presets}), got: {value!r}"
        )
    return cleaned


def validate_location(value: str) -> str:
    cleaned = value.strip().lower()
    if not LOCATION_RE.fullmatch(cleaned):
        raise UsageError(f"--location must be 'global' or a GCP region (e.g. us-central1), got: {value!r}")
    return cleaned


def validate_model(value: str) -> str:
    cleaned = value.strip()
    if not MODEL_RE.fullmatch(cleaned):
        raise UsageError(f"--model contains invalid characters: {value!r}")
    return cleaned


def config_path() -> Path:
    override = os.environ.get("NB3_CONFIG")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "nano-banana-vertex" / "config.json"


def load_saved_config() -> dict[str, Any]:
    path = config_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UsageError(f"Failed to read config file {path}: {exc}") from None
    if not isinstance(data, dict):
        raise UsageError(f"Config file {path} must contain a JSON object.")
    return data


def save_config(updates: dict[str, str | None]) -> tuple[Path, dict[str, Any]]:
    current = load_saved_config()
    for key, val in updates.items():
        if val is None:
            current.pop(key, None)
        else:
            current[key] = val
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path, current


def delete_config() -> tuple[Path, bool]:
    path = config_path()
    if path.exists():
        path.unlink()
        return path, True
    return path, False


def resolve_project(
    cli_value: str | None,
    *,
    saved: dict[str, Any] | None = None,
    gcloud_lookup: Callable[[], str | None] | None = None,
) -> tuple[str | None, str]:
    """Resolve GCP project ID with provenance label."""
    if cli_value:
        return validate_project_id(cli_value, "--project"), "flag:--project"

    for env_key in ("NB3_PROJECT", "GOOGLE_CLOUD_PROJECT"):
        env_val = os.environ.get(env_key, "").strip()
        if env_val:
            return validate_project_id(env_val, env_key), f"env:{env_key}"

    cfg = saved if saved is not None else load_saved_config()
    cfg_val = str(cfg.get("project", "")).strip()
    if cfg_val:
        return validate_project_id(cfg_val, "config.project"), f"config:{config_path()}"

    if gcloud_lookup is not None:
        gcloud_val = gcloud_lookup()
        if gcloud_val and PROJECT_ID_RE.fullmatch(gcloud_val):
            return gcloud_val, "gcloud:core.project"

    return None, "unresolved"


def resolve_quota_project(
    cli_value: str | None,
    *,
    saved: dict[str, Any] | None = None,
) -> tuple[str | None, str]:
    if cli_value:
        return validate_project_id(cli_value, "--quota-project"), "flag:--quota-project"

    env_val = os.environ.get("NB3_QUOTA_PROJECT", "").strip()
    if env_val:
        return validate_project_id(env_val, "NB3_QUOTA_PROJECT"), "env:NB3_QUOTA_PROJECT"

    cfg = saved if saved is not None else load_saved_config()
    cfg_val = str(cfg.get("quota_project", "")).strip()
    if cfg_val:
        return validate_project_id(cfg_val, "config.quota_project"), f"config:{config_path()}"

    return None, "unset"


def resolve_defaults(saved: dict[str, Any] | None = None) -> dict[str, str]:
    cfg = saved if saved is not None else load_saved_config()
    size = normalize_size(str(cfg.get("size") or DEFAULT_SIZE))
    location = validate_location(str(cfg.get("location") or DEFAULT_LOCATION))
    model = validate_model(str(cfg.get("model") or DEFAULT_MODEL))
    return {"size": size, "location": location, "model": model}
