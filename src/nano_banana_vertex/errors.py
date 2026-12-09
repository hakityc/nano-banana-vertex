"""Typed errors and semantic exit codes for CLI and Agent integrations."""

from __future__ import annotations

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_AUTH = 3
EXIT_PREFLIGHT = 4
EXIT_OUTPUT_EXISTS = 5
EXIT_API = 6


class NB3Error(Exception):
    """Base error carrying a semantic exit code and optional remediation hint."""

    exit_code: int = EXIT_ERROR

    def __init__(self, message: str, *, hint: str | None = None, exit_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        if exit_code is not None:
            self.exit_code = exit_code


class UsageError(NB3Error):
    exit_code = EXIT_USAGE


class AuthError(NB3Error):
    exit_code = EXIT_AUTH


class PreflightError(NB3Error):
    exit_code = EXIT_PREFLIGHT


class OutputExistsError(NB3Error):
    exit_code = EXIT_OUTPUT_EXISTS


class ApiError(NB3Error):
    exit_code = EXIT_API
