"""Vertex AI Nano Banana 3 HTTP client and PNG payload validator."""

from __future__ import annotations

import base64
import json
import struct
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import DEFAULT_LOCATION, DEFAULT_MODEL
from .auth import get_adc_access_token
from .errors import ApiError, AuthError, PreflightError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def build_endpoint(
    project: str,
    *,
    location: str = DEFAULT_LOCATION,
    model: str = DEFAULT_MODEL,
) -> str:
    return (
        f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/"
        f"publishers/google/models/{model}:generateContent"
    )


def build_payload(prompt: str, size: str) -> dict[str, Any]:
    return {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "candidateCount": 1,
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {
                "imageSize": size,
                "imageOutputOptions": {"mimeType": "image/png"},
            },
        },
    }


def _http_error_hint(status_code: int, message: str) -> str | None:
    lower = message.lower()
    if status_code == 401:
        return "Re-authenticate ADC: gcloud auth application-default login"
    if status_code == 403:
        if "quota project" in lower or "x-goog-user-project" in lower:
            return (
                "Set a quota project via --quota-project YOUR_PROJECT_ID or run: "
                "gcloud auth application-default set-quota-project YOUR_PROJECT_ID"
            )
        if "billing" in lower:
            return "Enable billing for the project in Google Cloud Console."
        if "aiplatform.googleapis.com" in lower or "disabled" in lower:
            return "Enable Vertex AI API: nb3 doctor --fix (or gcloud services enable aiplatform.googleapis.com)"
        return (
            "Run `nb3 doctor` to verify IAM (roles/aiplatform.user), billing, "
            "Vertex AI API status, and ADC quota project."
        )
    if status_code == 429:
        return "Rate limit or quota reached. Wait briefly before retrying."
    return None


def generate(
    endpoint: str,
    payload: dict[str, Any],
    *,
    quota_project: str | None = None,
    token_provider=get_adc_access_token,
    timeout: int = 240,
) -> tuple[dict[str, Any], float]:
    token = token_provider()
    request = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    if quota_project:
        request.add_unredirected_header("x-goog-user-project", quota_project)

    started = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.load(response)
    except HTTPError as error:
        try:
            detail = json.load(error).get("error", {})
        except (ValueError, AttributeError):
            detail = {}
        raw_message = str(detail.get("message", error.reason))
        safe_message = raw_message.replace(token, "[redacted]")
        hint = _http_error_hint(error.code, safe_message)
        if error.code == 401:
            raise AuthError(f"HTTP 401: {safe_message}", hint=hint) from None
        if error.code == 403:
            raise PreflightError(f"HTTP 403: {safe_message}", hint=hint) from None
        raise ApiError(f"HTTP {error.code}: {safe_message}", hint=hint) from None
    except (URLError, TimeoutError):
        raise ApiError(
            "Request failed in transit. Check usage before repeating the generation.",
            hint="Verify network/proxy access to aiplatform.googleapis.com.",
        ) from None

    return result, round(time.monotonic() - started, 2)


def read_png(result: dict[str, Any]) -> tuple[bytes, tuple[int, int]]:
    candidates = result.get("candidates", [])
    images = [
        part["inlineData"]
        for candidate in candidates
        for part in candidate.get("content", {}).get("parts", [])
        if not part.get("thought") and part.get("inlineData", {}).get("mimeType") == "image/png"
    ]
    if len(images) != 1 or not images[0].get("data"):
        reasons = [c.get("finishReason") for c in candidates]
        raise ApiError(f"Expected one PNG, got {len(images)}. Finish reasons: {reasons}")
    try:
        image = base64.b64decode(images[0]["data"], validate=True)
    except ValueError:
        raise ApiError("The returned image data is not valid base64.") from None
    if len(image) < 24 or image[:8] != PNG_SIGNATURE or image[12:16] != b"IHDR":
        raise ApiError("The returned image has an invalid PNG header.")
    return image, struct.unpack(">II", image[16:24])
