"""Entry point for the Windows build (PyInstaller)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# In a frozen build the bundled skins sit next to the executable (onedir) or
# under the extraction folder (onefile).
BASE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
os.environ.setdefault("CAT_MAOUS_SKINS", str(BASE / "skins"))

from catmaous.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
