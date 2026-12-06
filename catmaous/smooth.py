"""Procedural, cute chibi-cat painting.

Everything is drawn in a 100-unit tall space with the origin between the paws.
Skins only change colours and a few shape choices, which makes adding new cats
a matter of dropping another JSON file into the skins folder.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from .motion import Pose

NO_PEN = QPen(Qt.PenStyle.NoPen)
NO_BRUSH = QBrush(Qt.BrushStyle.NoBrush)


def _color(value: str | None, fallback: str, alpha: int | None = None) -> QColor:
    color = QColor(value or fallback)
    if not color.isValid():
        color = QColor(fallback)
    if alpha is not None:
        color.setAlpha(alpha)
    return color


class CatPainter:
    def __init__(self, skin: dict, show_shadow: bool = True) -> None:
        self.skin = skin
        self.show_shadow = show_shadow
        self._cache_key: tuple | None = None
        self._colors: dict[str, QColor] = {}
        self._unit = 1.0
        self.is_pixel = False

    # ------------------------------------------------------------------ colours
    def _refresh(self) -> None:
        skin = self.skin
        key = tuple(sorted((k, str(v)) for k, v in skin.items() if not isinstance(v, (dict, list))))
        if key == self._cache_key:
            return
        self._cache_key = key
        body = _color(skin.get("body"), "#f6b26b")
        outline = _color(skin.get("outline"), "") if skin.get("outline") else None
        if outline is None or not outline.isValid():
            outline = body.darker(158) if body.lightness() > 92 else body.lighter(148)
        self._colors = {
            "body": body,
            "body_dark": _color(skin.get("body_dark"), body.darker(112).name()),
            "belly": _color(skin.get("belly"), "#fff1dc"),
            "muzzle": _color(skin.get("muzzle"), "#fff6e8"),
            "stripe": _color(skin.get("stripe"), body.darker(125).name()),
            "ear_inner": _color(skin.get("ear_inner"), "#ff9fb4"),
            "nose": _color(skin.get("nose"), "#ff8aa1"),
            "blush": _color(skin.get("blush"), "#ff9db2"),
            "iris": _color(skin.get("iris"), "#6b4f3a"),
            "pupil": _color(skin.get("pupil"), "#2a2026"),
            "eye_shine": _color(skin.get("eye_shine"), "#ffffff"),
            "tail_tip": _color(skin.get("tail_tip"), "") if skin.get("tail_tip") else None,
            "collar": _color(skin.get("collar"), "") if skin.get("collar") else None,
            "bell": _color(skin.get("bell"), "#ffd166"),
            "whisker": _color(skin.get("whisker"), "#8a6a58"),
            "accent1": _color(skin.get("accent1"), "#f0f0f0"),
            "accent2": _color(skin.get("accent2"), "#3f3a3f"),
            "outline": outline,
            "paw": _color(skin.get("paw"), "") if skin.get("paw") else None,
            "shadow": QColor(24, 18, 26, 70),
            "zzz": QColor(126, 142, 168),
        }
        if self._colors["tail_tip"] is not None and not self._colors["tail_tip"].isValid():
            self._colors["tail_tip"] = None
        for optional in ("tail_tip", "collar", "paw"):
            if self._colors[optional] is not None and not self._colors[optional].isValid():
                self._colors[optional] = None

    # ------------------------------------------------------------------ helpers
    @property
    def c(self) -> dict[str, QColor]:
        self._refresh()
        return self._colors

    def _pattern(self) -> str:
        return str(self.skin.get("pattern") or "none")

    def _ear_style(self) -> str:
        return str(self.skin.get("ear_style") or "pointy")

    def _eye_style(self) -> str:
        return str(self.skin.get("eye_style") or "sparkle")

    def _tail_style(self) -> str:
        return str(self.skin.get("tail_style") or "curly")

    @staticmethod
    def _rounded_path(points: list[tuple[float, float]], radius: float = 2.0) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(*points[0])
        for x, y in points[1:]:
            path.lineTo(x, y)
        return path

    # ------------------------------------------------------------------- bounds
    def bounds(self, size: float) -> QRectF:
        """Everything this cat can paint, measured from the paws.

        Includes a raised tail and the floating “Zzz” of a sleeping cat.
        """
        unit = size / 100.0 * float(self.skin.get("size_scale") or 1.0)
        return QRectF(-64 * unit, -152 * unit, 128 * unit, 168 * unit)

    # --------------------------------------------------------------------- draw
    def draw(self, painter: QPainter, anchor: QPointF, size: float, pose: Pose) -> None:
        self._refresh()
        # ``size`` already includes the skin's size_scale in the caller.
        unit = size / 100.0 * float(self.skin.get("size_scale") or 1.0)
        if unit <= 0.01:
            return
        self._unit = unit

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Soft shadow stays on the ground and is never mirrored.
        if self.show_shadow:
            painter.save()
            painter.translate(anchor)
            painter.scale(unit, unit)
            gradient = QRadialGradient(QPointF(0, 0), 37)
            gradient.setColorAt(0.0, QColor(20, 14, 22, 62))
            gradient.setColorAt(0.55, QColor(20, 14, 22, 34))
            gradient.setColorAt(1.0, QColor(20, 14, 22, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawEllipse(QPointF(0, 1.0), 34, 7.5)
            painter.restore()

        painter.translate(anchor)
        painter.scale(unit * pose.facing, unit)
        painter.rotate(pose.lean)
        painter.translate(0, -pose.bob)
        sit = max(0.0, min(1.0, pose.sit))
        sleep = max(0.0, min(1.0, pose.sleep))
        painter.scale(1.0 + 0.035 * sleep, 1.0 - 0.075 * sit - 0.11 * sleep)
        painter.translate(0, 1.0 * sit + 2.0 * sleep)

        self._draw_tail(painter, pose, sit, sleep)
        self._draw_paws(painter, pose, hind=True)
        self._draw_body(painter, pose)
        self._draw_paws(painter, pose, hind=False)
        self._draw_head(painter, pose, sleep)
        if self.c["collar"] is not None:
            self._draw_collar(painter)

        painter.restore()
        self._draw_zzz(painter, anchor, size, pose)

    # --------------------------------------------------------------------- tail
    def _tail_path(self, pose: Pose, sit: float, sleep: float) -> tuple[QPainterPath, float]:
        sway = math.sin(pose.tail_phase) * 4.2
        style = self._tail_style()
        path = QPainterPath()
        if sleep > 0.45 or sit > 0.55:
            path.moveTo(-15, -17)
            path.cubicTo(-38, -20, -47, -5 + sway * 0.3, -31, 1.5)
            path.cubicTo(-20, 6, -7, 3.5, -4.5, -1.0)
        elif style == "upright":
            path.moveTo(-15, -25)
            path.cubicTo(-34, -28, -39, -68 + sway * 0.4, -28, -94 + sway * 0.5)
        elif style == "straight":
            path.moveTo(-16, -24)
            path.cubicTo(-34, -26, -44, -40 + sway * 0.4, -46, -59 + sway)
        elif style == "fluffy":
            path.moveTo(-15, -23)
            path.cubicTo(-37, -26, -48, -43 + sway * 0.4, -39, -62 + sway * 0.7)
            path.cubicTo(-34, -74 + sway, -25, -70, -25, -60)
        else:  # curly
            path.moveTo(-15, -24)
            path.cubicTo(-34, -27, -48, -43 + sway * 0.4, -40, -60 + sway * 0.8)
            path.cubicTo(-35, -72 + sway, -22, -69, -23, -58)
        thickness = 13.0 if (style == "fluffy" or self.skin.get("fluffy")) else 9.6
        return path, thickness

    def _draw_tail(self, painter: QPainter, pose: Pose, sit: float, sleep: float) -> None:
        c = self.c
        path, thickness = self._tail_path(pose, sit, sleep)
        painter.setBrush(NO_BRUSH)
        painter.setPen(QPen(c["outline"], thickness + 2.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)
        painter.setPen(QPen(c["body"], thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)

        pattern = self._pattern()
        if pattern in ("tabby", "spots"):
            painter.setPen(QPen(c["stripe"], 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for fraction in (0.28, 0.49, 0.70):
                point = path.pointAtPercent(fraction)
                angle = math.radians(path.angleAtPercent(fraction))
                dx, dy = -math.sin(angle), math.cos(angle)
                half = thickness * 0.46
                painter.drawLine(
                    QPointF(point.x() - dx * half, point.y() - dy * half),
                    QPointF(point.x() + dx * half, point.y() + dy * half),
                )
        elif pattern == "calico":
            painter.setPen(QPen(c["accent2"], 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for fraction in (0.35, 0.62):
                point = path.pointAtPercent(fraction)
                painter.drawPoint(point)

        tip = c["tail_tip"]
        if tip is not None:
            end = path.pointAtPercent(0.985)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tip)
            painter.drawEllipse(end, thickness * 0.52, thickness * 0.52)

    # --------------------------------------------------------------------- paws
    def _draw_paws(self, painter: QPainter, pose: Pose, hind: bool) -> None:
        c = self.c
        pattern = self._pattern()
        paw_color = c["paw"]
        if paw_color is None:
            paw_color = c["muzzle"] if pattern in ("tuxedo", "mask") else c["body"].lighter(106)
        amp = pose.walk_amp * (1.0 - 0.75 * min(1.0, pose.sit + pose.sleep))
        phase = pose.walk_phase
        entries = (
            [(-20.0, 0.0, 1.0), (20.0, math.pi, 1.0)]
            if hind
            else [(-8.5, math.pi, 0.0), (8.5, 0.0, 0.0)]
        )
        for base_x, offset, is_hind in entries:
            lift = max(0.0, math.sin(phase + offset)) * (2.7 if is_hind else 3.4) * amp
            step = math.cos(phase + offset) * 1.5 * amp
            x = base_x + step
            y = -2.2 - lift
            rx = 7.0 if is_hind else 6.4
            ry = 4.3 if is_hind else 4.7
            painter.setPen(QPen(c["outline"], 1.45))
            painter.setBrush(paw_color)
            painter.drawEllipse(QPointF(x, y), rx, ry)
            # toe lines
            painter.setPen(QPen(c["outline"], 0.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(NO_BRUSH)
            painter.drawLine(QPointF(x - 2.5, y + 0.2), QPointF(x - 2.1, y + 2.2))
            painter.drawLine(QPointF(x + 2.5, y + 0.2), QPointF(x + 2.1, y + 2.2))

    # --------------------------------------------------------------------- body
    def _body_path(self) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(-17.5, -6)
        path.cubicTo(-30, -13, -30.5, -39, -21, -53)
        path.cubicTo(-12, -64.5, 12, -64.5, 21, -53)
        path.cubicTo(30.5, -39, 30, -13, 17.5, -6)
        path.cubicTo(10.5, 0.5, -10.5, 0.5, -17.5, -6)
        path.closeSubpath()
        return path

    def _draw_body(self, painter: QPainter, pose: Pose) -> None:
        c = self.c
        pattern = self._pattern()
        body = self._body_path()

        gradient = QLinearGradient(0, -64, 0, 2)
        gradient.setColorAt(0.0, c["body"].lighter(109))
        gradient.setColorAt(0.72, c["body"])
        gradient.setColorAt(1.0, c["body_dark"])

        painter.setPen(QPen(c["outline"], 1.9))
        painter.setBrush(gradient)
        painter.drawPath(body)

        painter.save()
        painter.setClipPath(body)

        if pattern in ("tuxedo",):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["belly"])
            painter.drawEllipse(QPointF(0, -33), 15.5, 25.0)
            painter.drawEllipse(QPointF(0, -49), 11.5, 9.0)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["belly"])
            painter.drawEllipse(QPointF(0, -27), 13.0, 16.0)

        if pattern == "tabby":
            painter.setPen(QPen(c["stripe"], 4.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for y in (-51.0, -42.5, -34.0):
                path = QPainterPath()
                path.moveTo(-22, y)
                path.quadTo(0, y - 4.2, 22, y)
                painter.drawPath(path)
            painter.setPen(QPen(c["stripe"], 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for x in (-20, 20):
                painter.drawLine(QPointF(x, -50), QPointF(x * 0.74, -42))
        elif pattern == "calico":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["accent1"])
            painter.drawEllipse(QPointF(-14, -41), 13.5, 11.0)
            painter.setBrush(c["accent2"])
            painter.drawEllipse(QPointF(15, -23), 11.5, 9.5)
            painter.setBrush(c["accent1"])
            painter.drawEllipse(QPointF(9, -53), 8.0, 6.0)
        elif pattern == "spots":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["stripe"])
            for x, y, rx, ry in (
                (-13, -46, 5.5, 4.2),
                (10, -50, 4.3, 3.2),
                (17, -31, 5.2, 3.8),
                (-19, -28, 3.6, 2.8),
            ):
                painter.drawEllipse(QPointF(x, y), rx, ry)
        elif pattern == "mask":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["accent2"])
            painter.drawEllipse(QPointF(0, -57), 15.0, 9.0)

        if self.skin.get("fluffy"):
            painter.setPen(QPen(c["belly"], 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for y in (-48, -44, -40):
                path = QPainterPath()
                path.moveTo(-11, y)
                path.quadTo(-6, y + 3, 0, y)
                path.quadTo(6, y + 3, 11, y)
                painter.drawPath(path)

        painter.restore()

    # --------------------------------------------------------------------- head
    def _ear_path(self, side: int) -> QPainterPath:
        style = self._ear_style()
        path = QPainterPath()
        if style == "round":
            path.moveTo(25 * side, -76)
            path.cubicTo(28 * side, -88, 27 * side, -95, 21 * side, -98)
            path.cubicTo(14 * side, -101, 9 * side, -92, 3.5 * side, -86.5)
            path.quadTo(14 * side, -81, 25 * side, -76)
        else:
            path.moveTo(25 * side, -76)
            path.quadTo(26.5 * side, -92, 21 * side, -101)
            if style == "tufted":
                path.quadTo(16 * side, -95, 11.5 * side, -90.5)
                path.quadTo(9 * side, -93.5, 7.5 * side, -88)
            path.quadTo(12.5 * side, -95, 3.5 * side, -86.5)
            path.quadTo(14 * side, -80.5, 25 * side, -76)
        path.closeSubpath()
        return path

    def _inner_ear_path(self, side: int) -> QPainterPath:
        style = self._ear_style()
        path = QPainterPath()
        if style == "round":
            path.moveTo(20.5 * side, -79.5)
            path.cubicTo(23 * side, -87, 22 * side, -92, 18.5 * side, -94.5)
            path.cubicTo(14 * side, -95.5, 10 * side, -89, 6.5 * side, -85)
            path.quadTo(14 * side, -81.5, 20.5 * side, -79.5)
        else:
            path.moveTo(21 * side, -80)
            path.quadTo(21.5 * side, -90, 18 * side, -95.5)
            path.quadTo(11.5 * side, -89.5, 7.0 * side, -85.5)
            path.quadTo(14 * side, -81.5, 21 * side, -80)
        path.closeSubpath()
        return path

    def _draw_head(self, painter: QPainter, pose: Pose, sleep: float) -> None:
        c = self.c
        pattern = self._pattern()
        painter.save()
        painter.translate(0, -42)
        painter.rotate(pose.head_tilt)
        painter.translate(0, 42)

        ear_fill = c["accent2"] if pattern == "mask" else c["body"]
        twitch = pose.ear_twitch
        for side, angle in ((-1, -twitch * 0.75), (1, twitch * 0.75)):
            painter.save()
            painter.translate(20 * side, -79)
            painter.rotate(angle)
            painter.translate(-20 * side, 79)
            painter.setPen(QPen(c["outline"], 1.9))
            painter.setBrush(ear_fill)
            painter.drawPath(self._ear_path(side))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["ear_inner"])
            painter.drawPath(self._inner_ear_path(side))
            if self._ear_style() == "tufted":
                painter.setPen(QPen(c["muzzle"], 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(20 * side, -100), QPointF(18.5 * side, -104))
                painter.drawLine(QPointF(18 * side, -99), QPointF(16 * side, -102.5))
            painter.restore()

        head = QPainterPath()
        head.addEllipse(QPointF(0, -68), 26.5, 26.5)
        gradient = QLinearGradient(0, -94, 0, -42)
        gradient.setColorAt(0.0, c["body"].lighter(110))
        gradient.setColorAt(0.7, c["body"])
        gradient.setColorAt(1.0, c["body"].darker(104))
        painter.setPen(QPen(c["outline"], 1.9))
        painter.setBrush(gradient)
        painter.drawPath(head)

        painter.save()
        painter.setClipPath(head)
        if pattern == "tabby":
            painter.setPen(QPen(c["stripe"], 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for x, tilt in ((-6.0, -3.0), (0.0, 0.0), (6.0, 3.0)):
                path = QPainterPath()
                path.moveTo(x, -93)
                path.quadTo(x + tilt, -87, x + tilt * 1.4, -82)
                painter.drawPath(path)
            painter.setPen(QPen(c["stripe"], 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for side in (-1, 1):
                painter.drawLine(QPointF(22 * side, -76), QPointF(13 * side, -73))
                painter.drawLine(QPointF(23 * side, -70), QPointF(14 * side, -68))
        elif pattern == "calico":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["accent1"])
            painter.drawEllipse(QPointF(15, -82), 14.0, 11.0)
            painter.setBrush(c["accent2"])
            painter.drawEllipse(QPointF(-19, -57), 9.0, 6.0)
        elif pattern == "spots":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["stripe"])
            painter.drawEllipse(QPointF(16, -84), 6.0, 4.5)
            painter.drawEllipse(QPointF(-15, -80), 3.5, 2.6)
        elif pattern == "mask":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["accent2"])
            painter.drawEllipse(QPointF(0, -72), 20.0, 15.5)
            painter.setBrush(c["body"])
            painter.drawEllipse(QPointF(0, -86), 8.0, 5.0)
        elif pattern == "tuxedo":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["muzzle"])
            painter.drawEllipse(QPointF(0, -82), 9.0, 13.0)
        painter.restore()

        self._draw_face(painter, pose, sleep)
        painter.restore()

    def _draw_face(self, painter: QPainter, pose: Pose, sleep: float) -> None:
        c = self.c

        # Muzzle
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(c["muzzle"])
        painter.drawEllipse(QPointF(-6.4, -59.0), 9.6, 7.6)
        painter.drawEllipse(QPointF(6.4, -59.0), 9.6, 7.6)

        # Blush
        blush = QColor(c["blush"])
        blush.setAlpha(110)
        painter.setBrush(blush)
        painter.drawEllipse(QPointF(-18.2, -62.5), 5.4, 2.8)
        painter.drawEllipse(QPointF(18.2, -62.5), 5.4, 2.8)

        # Nose
        nose = QPainterPath()
        nose.moveTo(-3.6, -66.2)
        nose.quadTo(0, -67.2, 3.6, -66.2)
        nose.quadTo(2.8, -62.9, 0, -61.5)
        nose.quadTo(-2.8, -62.9, -3.6, -66.2)
        nose.closeSubpath()
        painter.setPen(QPen(c["nose"].darker(118), 0.7))
        painter.setBrush(c["nose"])
        painter.drawPath(nose)

        # Mouth
        painter.setPen(QPen(c["outline"], 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(NO_BRUSH)
        mouth = QPainterPath()
        mouth.moveTo(0, -61.3)
        mouth.lineTo(0, -59.6)
        mouth.quadTo(-3.2, -56.8, -6.4, -58.7)
        mouth.moveTo(0, -59.6)
        mouth.quadTo(3.2, -56.8, 6.4, -58.7)
        painter.drawPath(mouth)

        # Whiskers
        whisker = QColor(c["whisker"])
        whisker.setAlpha(165)
        painter.setPen(QPen(whisker, 0.95, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for side in (-1, 1):
            for y1, y2, bend in ((-62.0, -65.5, -4.0), (-60.0, -60.0, 0.0), (-58.2, -54.8, 4.0)):
                path = QPainterPath()
                path.moveTo(13.5 * side, y1)
                path.quadTo(24 * side, y1 + bend, 34 * side, y2)
                painter.drawPath(path)

        # Eyes
        open_amount = max(0.0, 1.0 - pose.blink) * max(0.0, 1.0 - sleep * 2.1)
        for side in (-1, 1):
            cx, cy = 10.8 * side, -70.8
            rx, ry = 5.5, 6.6
            if open_amount < 0.16:
                painter.setPen(QPen(c["pupil"], 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.setBrush(NO_BRUSH)
                path = QPainterPath()
                path.moveTo(cx - rx * 0.88, cy + 0.2)
                path.quadTo(cx, cy + 3.2, cx + rx * 0.88, cy + 0.2)
                painter.drawPath(path)
                continue

            eye = QPainterPath()
            eye.addEllipse(QPointF(cx, cy), rx, ry * open_amount)
            painter.save()
            painter.setClipPath(eye)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["iris"])
            painter.drawPath(eye)

            pupil_offset_x = pose.look_x * 1.7
            pupil_offset_y = pose.look_y * 1.5
            painter.setBrush(c["pupil"])
            painter.drawEllipse(
                QPointF(cx + pupil_offset_x, cy + pupil_offset_y),
                rx * 0.38,
                ry * open_amount * 0.73,
            )
            # Highlights
            shine = c["eye_shine"]
            painter.setBrush(QColor(shine.red(), shine.green(), shine.blue(), 240))
            painter.drawEllipse(QPointF(cx - 1.8, cy - 2.2), 2.0, 2.3)
            painter.setBrush(QColor(shine.red(), shine.green(), shine.blue(), 190))
            painter.drawEllipse(QPointF(cx + 1.7, cy + 2.2), 0.95, 1.05)
            if self._eye_style() == "sparkle":
                painter.setBrush(QColor(255, 255, 255, 225))
                star = QPainterPath()
                sx, sy = cx + 2.4, cy - 3.1
                star.moveTo(sx, sy - 2.0)
                star.quadTo(sx + 0.5, sy - 0.5, sx + 2.0, sy)
                star.quadTo(sx + 0.5, sy + 0.5, sx, sy + 2.0)
                star.quadTo(sx - 0.5, sy + 0.5, sx - 2.0, sy)
                star.quadTo(sx - 0.5, sy - 0.5, sx, sy - 2.0)
                painter.drawPath(star)
            painter.restore()

            painter.setPen(QPen(c["outline"], 1.15))
            painter.setBrush(NO_BRUSH)
            painter.drawPath(eye)

        if self._eye_style() == "sleepy" and open_amount > 0.4:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["body"])
            for side in (-1, 1):
                painter.drawChord(
                    QRectF(10.8 * side - 5.8, -79.0, 11.6, 11.0),
                    0,
                    180 * 16,
                )

    # ------------------------------------------------------------------- collar
    def _draw_collar(self, painter: QPainter) -> None:
        c = self.c
        path = QPainterPath()
        path.moveTo(-17.5, -47.5)
        path.quadTo(0, -38.5, 17.5, -47.5)
        painter.setPen(QPen(c["outline"], 5.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(NO_BRUSH)
        painter.drawPath(path)
        painter.setPen(QPen(c["collar"], 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(path)

        painter.setPen(QPen(c["bell"].darker(150), 0.8))
        painter.setBrush(c["bell"])
        painter.drawEllipse(QPointF(0, -41.2), 3.7, 3.7)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 150))
        painter.drawEllipse(QPointF(-1.1, -42.2), 1.1, 1.1)

    # ---------------------------------------------------------------------- zzz
    def _draw_zzz(self, painter: QPainter, anchor: QPointF, size: float, pose: Pose) -> None:
        if pose.sleep < 0.18:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(10, int(size * 0.16)))
        painter.setFont(font)
        base_x = anchor.x() + size * 0.36
        base_y = anchor.y() - size * 0.92
        for index in range(3):
            phase = (pose.time * 0.32 + index / 3.0) % 1.0
            alpha = int(200 * pose.sleep * (1.0 - phase) * min(1.0, phase * 6.0))
            if alpha <= 4:
                continue
            color = QColor(self.c["zzz"])
            color.setAlpha(alpha)
            painter.setPen(color)
            x = base_x + math.sin(phase * math.tau) * size * 0.035
            y = base_y - phase * size * 0.42
            painter.drawText(QPointF(x, y), "Z")
        painter.restore()


# ------------------------------------------------------------------ yarn ball
def draw_yarn_ball(
    painter: QPainter, center: QPointF, radius: float, spin: float
) -> None:
    """A soft ball of wool for the smooth (vector) skins."""
    if radius <= 1.0:
        return
    r = float(radius)
    base = QColor("#e0648a")
    light = QColor("#ff9fba")
    dark = QColor("#a83f60")
    outline = QColor("#4a2233")

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    gradient = QRadialGradient(
        QPointF(center.x() - r * 0.30, center.y() - r * 0.36), r * 1.25
    )
    gradient.setColorAt(0.0, light)
    gradient.setColorAt(0.55, base)
    gradient.setColorAt(1.0, dark)
    painter.setPen(QPen(outline, max(1.0, r * 0.10)))
    painter.setBrush(gradient)
    painter.drawEllipse(center, r * 0.90, r * 0.90)

    painter.setPen(
        QPen(
            dark.lighter(118),
            max(0.8, r * 0.085),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
    )
    painter.setBrush(NO_BRUSH)
    wobble = math.sin(spin) * r * 0.12
    for index in range(3):
        offset = (index - 1) * r * 0.42
        path = QPainterPath()
        path.moveTo(center.x() - r * 0.72, center.y() + offset - r * 0.10)
        path.cubicTo(
            center.x() - r * 0.22,
            center.y() + offset - r * 0.55 + wobble,
            center.x() + r * 0.22,
            center.y() + offset + r * 0.55 + wobble,
            center.x() + r * 0.72,
            center.y() + offset + r * 0.10,
        )
        painter.drawPath(path)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 245, 250, 210))
    painter.drawEllipse(
        QPointF(center.x() - r * 0.34, center.y() - r * 0.38), r * 0.17, r * 0.13
    )
    painter.restore()
