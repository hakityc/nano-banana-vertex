"""Unit tests for nano-banana-vertex (zero external test dependencies)."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from nano_banana_vertex import cli, config, doctor, errors, storage, vertex


def _make_fake_png(width: int = 864, height: int = 1152) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_chunk = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + b"\x00\x00\x00\x00"
    return vertex.PNG_SIGNATURE + ihdr_chunk


class ConfigAndValidationTests(unittest.TestCase):
    def test_size_presets_and_validation(self):
        self.assertEqual(config.normalize_size("3:4"), "864x1152")
        self.assertEqual(config.normalize_size("4:3"), "1152x864")
        self.assertEqual(config.normalize_size("16:9"), "1280x720")
        self.assertEqual(config.normalize_size("1024x1024"), "1024x1024")
        with self.assertRaises(errors.UsageError):
            config.normalize_size("0x100")
        with self.assertRaises(errors.UsageError):
            config.normalize_size("large")

    def test_project_resolution_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.json"
            with mock.patch.dict(os.environ, {"NB3_CONFIG": str(cfg_file)}, clear=False):
                os.environ.pop("NB3_PROJECT", None)
                os.environ.pop("GOOGLE_CLOUD_PROJECT", None)
                config.save_config({"project": "cfg-project-01"})

                proj, src = config.resolve_project("flag-project-01", gcloud_lookup=lambda: "gcloud-proj-01")
                self.assertEqual(proj, "flag-project-01")
                self.assertEqual(src, "flag:--project")

                with mock.patch.dict(os.environ, {"NB3_PROJECT": "env-project-01"}):
                    proj, src = config.resolve_project(None, gcloud_lookup=lambda: "gcloud-proj-01")
                    self.assertEqual(proj, "env-project-01")
                    self.assertEqual(src, "env:NB3_PROJECT")

                proj, src = config.resolve_project(None, gcloud_lookup=lambda: "gcloud-proj-01")
                self.assertEqual(proj, "cfg-project-01")
                self.assertTrue(src.startswith("config:"))

                config.delete_config()
                proj, src = config.resolve_project(None, gcloud_lookup=lambda: "gcloud-proj-01")
                self.assertEqual(proj, "gcloud-proj-01")
                self.assertEqual(src, "gcloud:core.project")


class StorageTests(unittest.TestCase):
    def test_no_clobber_and_auto_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "poster.png"
            data = _make_fake_png()
            written1 = storage.write_png_atomic(target, data)
            self.assertEqual(written1, target)

            with self.assertRaises(errors.OutputExistsError) as ctx:
                storage.write_png_atomic(target, data, auto_rename=False)
            self.assertEqual(ctx.exception.exit_code, errors.EXIT_OUTPUT_EXISTS)

            written2 = storage.write_png_atomic(target, data, auto_rename=True)
            self.assertEqual(written2, Path(tmp) / "poster-2.png")

            written3 = storage.write_png_atomic(target, data, auto_rename=True)
            self.assertEqual(written3, Path(tmp) / "poster-3.png")

    def test_reject_symlink_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.png"
            link = Path(tmp) / "link.png"
            link.symlink_to(real)
            with self.assertRaises(errors.OutputExistsError):
                storage.check_output_available(link)


class VertexClientTests(unittest.TestCase):
    def test_read_png_skips_thought_parts_and_unpacks_dimensions(self):
        raw = _make_fake_png(1280, 720)
        b64 = base64.b64encode(raw).decode("ascii")
        response = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "inlineData": {"mimeType": "image/png", "data": b64}},
                            {"text": "Generated poster"},
                            {"inlineData": {"mimeType": "image/png", "data": b64}},
                        ]
                    }
                }
            ]
        }
        img, dims = vertex.read_png(response)
        self.assertEqual(img, raw)
        self.assertEqual(dims, (1280, 720))

    def test_http_error_redacts_token_and_maps_exit_codes(self):
        secret = "mock-oauth-token-fixture"
        body = json.dumps({"error": {"message": f"Invalid quota project for {secret}"}}).encode("utf-8")
        http_err = HTTPError(
            url="https://aiplatform.googleapis.com/test",
            code=403,
            msg="Forbidden",
            hdrs=None,
            fp=io.BytesIO(body),
        )
        with mock.patch("nano_banana_vertex.vertex.urlopen", side_effect=http_err):
            with self.assertRaises(errors.PreflightError) as ctx:
                vertex.generate(
                    "https://aiplatform.googleapis.com/test",
                    {"contents": []},
                    token_provider=lambda: secret,
                )
        self.assertEqual(ctx.exception.exit_code, errors.EXIT_PREFLIGHT)
        self.assertNotIn(secret, ctx.exception.message)
        self.assertIn("[redacted]", ctx.exception.message)
        self.assertIn("quota-project", ctx.exception.hint or "")


class CliTests(unittest.TestCase):
    def test_legacy_flat_flags_dry_run(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = cli.main(
                [
                    "--project",
                    "my-image-project",
                    "--prompt",
                    "A minimalist poster",
                    "--size",
                    "16:9",
                    "--out",
                    "out.png",
                    "--quota-project",
                    "my-quota-project",
                    "--dry-run",
                ]
            )
        self.assertEqual(code, errors.EXIT_OK)
        parsed = json.loads(stdout.getvalue())
        self.assertEqual(
            parsed["endpoint"],
            "https://aiplatform.googleapis.com/v1/projects/my-image-project/locations/global/"
            "publishers/google/models/gemini-nano-banana-3:generateContent",
        )
        self.assertEqual(parsed["quota_project"], "my-quota-project")
        self.assertEqual(parsed["request"]["generationConfig"]["imageConfig"]["imageSize"], "1280x720")

    def test_generate_end_to_end_mocked(self):
        raw = _make_fake_png(864, 1152)
        b64 = base64.b64encode(raw).decode("ascii")
        fake_response = {
            "modelVersion": "gemini-nano-banana-3",
            "responseId": "resp-123",
            "usageMetadata": {"totalTokenCount": 420},
            "candidates": [
                {"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": b64}}]}}
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "market.png"
            stdout = io.StringIO()
            with mock.patch("nano_banana_vertex.cli.generate", return_value=(fake_response, 1.25)):
                with contextlib.redirect_stdout(stdout):
                    code = cli.main(
                        [
                            "gen",
                            "--project",
                            "my-image-project",
                            "--prompt",
                            "Weekend market poster",
                            "--out",
                            str(out_path),
                        ]
                    )
            self.assertEqual(code, errors.EXIT_OK)
            self.assertTrue(out_path.is_file())
            summary = json.loads(stdout.getvalue())
            self.assertEqual(summary["actual_size"], "864x1152")
            self.assertEqual(summary["file"], str(out_path))
            self.assertEqual(summary["usage"]["totalTokenCount"], 420)


class DoctorTests(unittest.TestCase):
    def test_doctor_fix_enables_vertex_api(self):
        def fake_run_gcloud(args, *, timeout=45):
            if args[:2] == ["auth", "list"]:
                return subprocess.CompletedProcess(args, 0, "user@example.com\n", "")
            if args[:3] == ["billing", "projects", "describe"]:
                return subprocess.CompletedProcess(args, 0, "True\n", "")
            if args[:2] == ["services", "list"]:
                return subprocess.CompletedProcess(args, 0, "\n", "")
            if args[:2] == ["services", "enable"]:
                return subprocess.CompletedProcess(args, 0, "Operation finished\n", "")
            raise AssertionError(f"Unexpected gcloud call: {args}")

        with (
            mock.patch("nano_banana_vertex.doctor.find_gcloud", return_value="/usr/bin/gcloud"),
            mock.patch("nano_banana_vertex.doctor.run_gcloud", side_effect=fake_run_gcloud),
            mock.patch("nano_banana_vertex.doctor.get_adc_access_token", return_value="fake-token"),
            mock.patch(
                "nano_banana_vertex.doctor.inspect_adc_metadata",
                return_value={
                    "path": "/tmp/adc.json",
                    "exists": True,
                    "type": "authorized_user",
                    "quota_project_id": "my-image-project",
                },
            ),
        ):
            report_no_fix, code_no_fix = doctor.run_doctor(project_arg="my-image-project", fix=False)
            self.assertEqual(code_no_fix, errors.EXIT_PREFLIGHT)
            self.assertFalse(report_no_fix["ok"])

            report_fix, code_fix = doctor.run_doctor(project_arg="my-image-project", fix=True)
            self.assertEqual(code_fix, errors.EXIT_OK)
            self.assertTrue(report_fix["ok"])


if __name__ == "__main__":
    unittest.main()
