"""Developer preview: render every skin and a few poses to one PNG."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from catmaous.motion import Pose  # noqa: E402
from catmaous.painter import CatPainter  # noqa: E402
from catmaous.skins import load_skins  # noqa: E402


def main() -> None:
    app = QApplication(sys.argv)
    skins = load_skins()
    preferred = ["miso", "snow", "midnight", "calico", "mocha", "tuxedo"]
    names = [name for name in preferred if name in skins]
    for name in skins:
        if len(names) >= 6:
            break
        if name not in names:
            names.append(name)
    cell_w, cell_h = 300, 330
    cols = 3
    rows = (len(names) + cols - 1) // cols
    width = cols * cell_w
    height = rows * cell_h + 260
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#f7efe6"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    bg = QLinearGradient(0, 0, 0, height)
    bg.setColorAt(0, QColor("#fdf8f1"))
    bg.setColorAt(1, QColor("#efe2d1"))
    painter.fillRect(image.rect(), bg)

    painter.setPen(QColor("#5b4a3f"))
    title = QFont()
    title.setPixelSize(30)
    title.setBold(True)
    painter.setFont(title)
    painter.drawText(QRectF(0, 18, width, 44), Qt.AlignmentFlag.AlignCenter, "Cat Maous — skin preview")

    poses = [
        Pose(state="sit", sit=1.0, head_tilt=2.0, tail_phase=1.2, look_x=0.35, look_y=-0.15),
        Pose(state="walk", sit=0.0, walk_phase=1.4, walk_amp=1.0, bob=1.8, lean=2.0, tail_phase=2.4, look_y=-0.1),
        Pose(state="sleep", sit=1.0, sleep=1.0, head_tilt=-3.0, tail_phase=3.0, time=1.5),
    ]
    for index, skin_id in enumerate(names):
        skin = skins[skin_id]
        col = index % cols
        row = index // cols
        x0 = col * cell_w
        y0 = 90 + row * cell_h
        card = QRectF(x0 + 12, y0 + 8, cell_w - 24, cell_h - 24)
        painter.setPen(QColor(255, 255, 255, 150))
        painter.setBrush(QColor(255, 255, 255, 118))
        painter.drawRoundedRect(card, 22, 22)

        label = QFont()
        label.setPixelSize(17)
        label.setBold(True)
        painter.setFont(label)
        painter.setPen(QColor("#6a5142"))
        painter.drawText(QRectF(x0, y0 + cell_h - 54, cell_w, 26), Qt.AlignmentFlag.AlignCenter,
                         f"{skin['name']} · {skin['name_ar']}")

        painter.save()
        painter.setClipRect(card)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 60))
        painter.drawEllipse(QPointF(x0 + cell_w / 2, y0 + cell_h - 88), 92, 13)
        painter.restore()

        cat_painter = CatPainter(skin)
        anchor = QPointF(x0 + cell_w / 2 + 10, y0 + cell_h - 70)
        cat_painter.draw(painter, anchor, 165, poses[index % len(poses)])

    # A little walking filmstrip for the first skin.
    strip_top = 90 + rows * cell_h - 12
    cat_painter = CatPainter(skins[names[0]])
    for i in range(8):
        pose = Pose(
            state="walk",
            walk_phase=i * 0.8,
            walk_amp=1.0,
            bob=2.0,
            lean=2.5,
            tail_phase=i * 0.7,
            head_tilt=2.0 * (1 if i % 2 else -1),
        )
        cat_painter.draw(
            painter,
            QPointF(70 + i * (width - 140) / 7, strip_top + 74),
            82,
            pose,
        )
    painter.end()
    out = Path("/tmp/cat_maous_preview.png")
    image.save(str(out))
    print(out, image.width(), image.height())
    app.quit()


if __name__ == "__main__":
    main()
