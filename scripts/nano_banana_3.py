#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Standalone & Skill-compatible entrypoint for Nano Banana 3 (Vertex AI / ADC).

Works both when the package is installed (`nb3`) and directly from the skill/repo
directory without `pip install` (`python3 scripts/nano_banana_3.py ...`).
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from nano_banana_vertex.cli import main

if __name__ == "__main__":
    sys.exit(main())
