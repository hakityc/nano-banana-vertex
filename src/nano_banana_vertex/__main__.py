"""Allow `python3 -m nano_banana_vertex` execution."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
