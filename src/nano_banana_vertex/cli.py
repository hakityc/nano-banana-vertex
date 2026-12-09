"""Command-line interface for nano-banana-vertex (`nb3`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import DEFAULT_LOCATION, DEFAULT_MODEL, DEFAULT_SIZE, __version__
from .auth import get_gcloud_default_project
from .config import (
    SIZE_PRESETS,
    config_path,
    delete_config,
    load_saved_config,
    normalize_size,
    resolve_defaults,
    resolve_project,
    resolve_quota_project,
    save_config,
    validate_location,
    validate_model,
    validate_project_id,
)
from .doctor import format_doctor_report, run_doctor
from .errors import EXIT_ERROR, EXIT_OK, NB3Error, UsageError
from .storage import check_output_available, write_png_atomic
from .vertex import build_endpoint, build_payload, generate, read_png

KNOWN_SUBCOMMANDS = {"generate", "gen", "doctor", "config"}


def _normalize_argv(argv: Sequence[str]) -> list[str]:
    """Allow legacy flat invocations like `nano_banana_3.py --project ... --prompt ... --out ...`."""
    args = list(argv)
    if not args:
        return args
    first = args[0]
    if first in KNOWN_SUBCOMMANDS or first in ("-h", "--help", "-V", "--version"):
        return args
    if first.startswith("-"):
        return ["generate", *args]
    return args


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nb3",
        description="Generate PNG images with Nano Banana 3 on Google Cloud Vertex AI using local ADC credentials.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command")

    # generate / gen
    gen = subparsers.add_parser(
        "generate",
        aliases=["gen"],
        help="Generate a PNG image via Vertex AI Nano Banana 3.",
    )
    gen.add_argument(
        "--project",
        help="Google Cloud project ID (falls back to NB3_PROJECT, GOOGLE_CLOUD_PROJECT, config, or gcloud default)",
    )
    source = gen.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt", help="Image prompt text (pass '-' to read UTF-8 prompt from stdin)")
    source.add_argument("--prompt-file", type=Path, help="Path to a UTF-8 prompt text file")
    source.add_argument("--prompt-stdin", action="store_true", help="Read UTF-8 prompt from standard input")

    preset_help = ", ".join(f"{k}={v}" for k, v in SIZE_PRESETS.items())
    gen.add_argument(
        "--size",
        help=f"WIDTHxHEIGHT or preset ({preset_help}); defaults to config or {DEFAULT_SIZE}",
    )
    gen.add_argument("--out", type=Path, required=True, help="Output .png path (must not already exist unless --auto-rename)")
    gen.add_argument(
        "--auto-rename",
        action="store_true",
        help="If --out already exists, save to name-2.png, name-3.png, ... instead of exiting",
    )
    gen.add_argument("--quota-project", help="Optional quota project for x-goog-user-project header")
    gen.add_argument("--location", help=f"Vertex AI location (default: config or {DEFAULT_LOCATION})")
    gen.add_argument("--model", help=f"Vertex AI model ID (default: config or {DEFAULT_MODEL})")
    gen.add_argument(
        "--dry-run",
        action="store_true",
        help="Print endpoint and request payload locally without authenticating or submitting",
    )

    # doctor
    doc = subparsers.add_parser(
        "doctor",
        help="Check gcloud CLI, project ID, ADC login, quota project, billing, and Vertex AI API.",
    )
    doc.add_argument("--project", help="Google Cloud project ID to inspect")
    doc.add_argument("--quota-project", help="Optional quota project override to inspect")
    doc.add_argument(
        "--fix",
        action="store_true",
        help="Automatically enable aiplatform.googleapis.com if disabled on the target project",
    )
    doc.add_argument("--json", action="store_true", dest="as_json", help="Print machine-readable JSON report")

    # config
    cfg = subparsers.add_parser("config", help="View or update local default settings (stores no credentials).")
    cfg_sub = cfg.add_subparsers(dest="config_action")

    cfg_show = cfg_sub.add_parser("show", help="Show effective resolved configuration")
    cfg_show.add_argument("--json", action="store_true", dest="as_json", help="Output as JSON")

    cfg_set = cfg_sub.add_parser("set", help="Save default project, quota project, size, location, or model")
    cfg_set.add_argument("--project", help="Default Google Cloud project ID")
    cfg_set.add_argument("--quota-project", help="Default quota project ID (pass '' to clear)")
    cfg_set.add_argument("--size", help=f"Default size (WIDTHxHEIGHT or {preset_help})")
    cfg_set.add_argument("--location", help="Default Vertex AI location (e.g. global)")
    cfg_set.add_argument("--model", help="Default Vertex AI model ID")

    cfg_sub.add_parser("unset", help="Delete the local config file")

    return parser


def _read_prompt(args: argparse.Namespace) -> str:
    if args.prompt_file is not None:
        try:
            prompt = args.prompt_file.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise UsageError(f"Could not read --prompt-file {args.prompt_file}: {exc}") from None
    elif args.prompt_stdin or args.prompt == "-":
        prompt = sys.stdin.read()
    else:
        prompt = args.prompt or ""

    if not prompt.strip():
        raise UsageError("Provide a nonempty prompt.")
    return prompt


def _cmd_generate(args: argparse.Namespace) -> int:
    saved = load_saved_config()
    defaults = resolve_defaults(saved)

    project, _ = resolve_project(
        args.project,
        saved=saved,
        gcloud_lookup=None if args.dry_run else get_gcloud_default_project,
    )
    if not project:
        raise UsageError(
            "No Google Cloud project ID found.",
            hint=(
                "Pass --project YOUR_PROJECT_ID, set NB3_PROJECT/GOOGLE_CLOUD_PROJECT, "
                "or run `nb3 config set --project YOUR_PROJECT_ID`."
            ),
        )

    quota_project, _ = resolve_quota_project(args.quota_project, saved=saved)
    size = normalize_size(args.size or defaults["size"])
    location = validate_location(args.location or defaults["location"])
    model = validate_model(args.model or defaults["model"])
    prompt = _read_prompt(args)

    endpoint = build_endpoint(project, location=location, model=model)
    payload = build_payload(prompt, size)

    if args.dry_run:
        preview: dict[str, object] = {"endpoint": endpoint, "request": payload}
        if quota_project:
            preview["quota_project"] = quota_project
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return EXIT_OK

    check_output_available(args.out, auto_rename=args.auto_rename)
    result, elapsed = generate(endpoint, payload, quota_project=quota_project)
    image, dimensions = read_png(result)
    written_path = write_png_atomic(args.out, image, auto_rename=args.auto_rename)

    print(
        json.dumps(
            {
                "model": result.get("modelVersion") or model,
                "project": project,
                "file": str(written_path),
                "requested_size": size,
                "actual_size": f"{dimensions[0]}x{dimensions[1]}",
                "elapsed_seconds": elapsed,
                "response_id": result.get("responseId"),
                "usage": result.get("usageMetadata"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return EXIT_OK


def _cmd_doctor(args: argparse.Namespace) -> int:
    report, exit_code = run_doctor(
        project_arg=args.project,
        quota_project_arg=args.quota_project,
        fix=args.fix,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_doctor_report(report))
    return exit_code


def _cmd_config(args: argparse.Namespace) -> int:
    action = args.config_action or "show"
    if action == "show":
        saved = load_saved_config()
        project, project_src = resolve_project(None, saved=saved, gcloud_lookup=get_gcloud_default_project)
        quota_project, quota_src = resolve_quota_project(None, saved=saved)
        defaults = resolve_defaults(saved)
        info = {
            "config_file": str(config_path()),
            "saved": saved,
            "effective": {
                "project": project,
                "project_source": project_src,
                "quota_project": quota_project,
                "quota_project_source": quota_src,
                **defaults,
            },
        }
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return EXIT_OK

    if action == "set":
        updates: dict[str, str | None] = {}
        if args.project is not None:
            updates["project"] = validate_project_id(args.project, "--project")
        if args.quota_project is not None:
            updates["quota_project"] = (
                None if args.quota_project == "" else validate_project_id(args.quota_project, "--quota-project")
            )
        if args.size is not None:
            updates["size"] = normalize_size(args.size)
        if args.location is not None:
            updates["location"] = validate_location(args.location)
        if args.model is not None:
            updates["model"] = validate_model(args.model)
        if not updates:
            raise UsageError("Provide at least one option to update (e.g. --project YOUR_PROJECT_ID).")
        path, data = save_config(updates)
        print(json.dumps({"config_file": str(path), "saved": data}, ensure_ascii=False, indent=2))
        return EXIT_OK

    if action == "unset":
        path, deleted = delete_config()
        print(json.dumps({"config_file": str(path), "deleted": deleted}, ensure_ascii=False, indent=2))
        return EXIT_OK

    raise UsageError(f"Unknown config action: {action}")


def run(argv: Sequence[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    normalized = _normalize_argv(raw)
    parser = _build_parser()
    if not normalized:
        parser.print_help()
        return EXIT_OK

    args = parser.parse_args(normalized)
    if args.command in ("generate", "gen"):
        return _cmd_generate(args)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "config":
        return _cmd_config(args)
    parser.print_help()
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    try:
        code = run(argv)
    except NB3Error as error:
        print(f"Error: {error.message}", file=sys.stderr)
        if error.hint:
            print(f"Hint: {error.hint}", file=sys.stderr)
        return error.exit_code
    except OSError as error:
        print(f"Error: {error}", file=sys.stderr)
        return EXIT_ERROR
    return code


if __name__ == "__main__":
    sys.exit(main())
