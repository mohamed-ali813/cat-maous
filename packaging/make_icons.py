"""Render the cat icon to PNG sizes and a Windows .ico.

Run from the repository root:

    python3 packaging/make_icons.py

The desktop settings/tray icon is drawn in code (``settings.make_app_icon``);
this script reuses it so the packaged apps and the GitHub releases carry the
same picture.  It needs PyQt6 but no display (it uses the offscreen platform).
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from catmaous.settings import make_app_icon  # noqa: E402


def png_bytes(size: int) -> bytes:
    icon = make_app_icon(size)
    pixmap = icon.pixmap(size, size)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    buffer.close()
    return bytes(data.data())


def write_ico(path: Path, sizes: tuple[int, ...] = (16, 32, 48, 64, 128, 256)) -> None:
    images = [png_bytes(size) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    payload = b""
    for size, image in zip(sizes, images):
        entries += struct.pack(
            "<BBBBHHII",
            0 if size >= 256 else size,
            0 if size >= 256 else size,
            0,
            0,
            1,
            32,
            len(image),
            offset,
        )
        offset += len(image)
        payload += image
    path.write_bytes(header + entries + payload)


def main() -> int:
    app = QApplication([])
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    for size in (64, 256, 512):
        path = assets / f"cat-maous-{size}.png"
        path.write_bytes(png_bytes(size))
        print("wrote", path)
    ico = assets / "cat-maous.ico"
    write_ico(ico)
    print("wrote", ico)
    app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
