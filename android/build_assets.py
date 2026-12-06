"""Copy the shared skins and icons into the buildozer source tree.

The skins live at the repository root, so they are copied in before a build
instead of being duplicated in git.  Run from the ``android`` folder.
"""

from __future__ import annotations

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKINS = ROOT / "skins"
ASSETS = HERE / "assets"


def main() -> int:
    target = ASSETS / "skins"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    copied = 0
    for path in sorted(SKINS.glob("*.json")):
        if path.name.startswith("_"):
            continue
        shutil.copy2(path, target / path.name)
        copied += 1
    print(f"copied {copied} skins to {target}")

    icon = ASSETS / "icon-512.png"
    source = ROOT / "assets" / "cat-maous-512.png"
    if source.is_file():
        shutil.copy2(source, icon)
        print(f"icon: {icon}")
    else:
        print("warning: assets/cat-maous-512.png is missing; buildozer needs assets/icon-512.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
