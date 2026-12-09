"""Safe, atomic PNG file output utilities with no-clobber protection."""

from __future__ import annotations

from pathlib import Path

from .errors import OutputExistsError, UsageError


def validate_output_path(out: Path) -> Path:
    if out.suffix.lower() != ".png":
        raise UsageError(f"--out must end in .png, got: {out}")
    return out


def _candidate_paths(target: Path):
    yield target
    stem = target.stem
    suffix = target.suffix
    parent = target.parent
    index = 2
    while True:
        yield parent / f"{stem}-{index}{suffix}"
        index += 1


def check_output_available(target: Path, *, auto_rename: bool = False) -> Path:
    """Validate that output path can be created without overwriting existing files."""
    validate_output_path(target)
    if not auto_rename:
        if target.exists() or target.is_symlink():
            raise OutputExistsError(
                f"Output already exists: {target}",
                hint="Choose a new --out path, or pass --auto-rename to save with a numeric suffix.",
            )
        return target
    for candidate in _candidate_paths(target):
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
    raise OutputExistsError(f"Could not find an available filename for: {target}")


def write_png_atomic(target: Path, data: bytes, *, auto_rename: bool = False) -> Path:
    """Write PNG bytes using exclusive file creation ('xb') so existing files are never overwritten."""
    validate_output_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)

    if not auto_rename:
        if target.exists() or target.is_symlink():
            raise OutputExistsError(
                f"Output already exists: {target}",
                hint="Choose a new --out path, or pass --auto-rename to save with a numeric suffix.",
            )
        try:
            with target.open("xb") as handle:
                handle.write(data)
        except FileExistsError:
            raise OutputExistsError(
                f"Output already exists: {target}",
                hint="Choose a new --out path, or pass --auto-rename to save with a numeric suffix.",
            ) from None
        return target

    for candidate in _candidate_paths(target):
        if candidate.is_symlink():
            continue
        try:
            with candidate.open("xb") as handle:
                handle.write(data)
            return candidate
        except FileExistsError:
            continue
    raise OutputExistsError(f"Could not atomically create output file for: {target}")
