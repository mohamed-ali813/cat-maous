
"""Entry point for the Linux AppImage build."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
os.environ.setdefault("CAT_MAOUS_SKINS", str(BASE / "skins"))

from catmaous.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
