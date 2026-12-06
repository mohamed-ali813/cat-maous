"""Hand-crafted pixel-art cat sprites.

The cat is drawn on a small pixel canvas using a deliberately limited palette
and no anti-aliasing, then scaled up with nearest-neighbour filtering.  A skin
can ask for a coarser or finer sprite with ``pixel_rows`` (the user skins use
22–30 rows, the bundled ones 40).

Animation is frame based: breathing, tail sway, blinking, looking at the
cursor, a four-frame walk cycle and a curled-up sleeping pose.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap

from .motion import Pose

BASE = 40.0          # all coordinates below are expressed in this design space
FEET_ROW = 38.0      # the paws stand on this row


# --------------------------------------------------------------------- palette
def _color(value: str | None, fallback: str) -> QColor:
    color = QColor(value or fallback)
    if not color.isValid():
        color = QColor(fallback)
    return color


def _palette(skin: dict) -> dict[str, QColor]:
    body = _color(skin.get("body"), "#f4a950")
    body_dark = _color(skin.get("body_dark"), body.darker(118).name())
    outline = _color(skin.get("outline"), "") if skin.get("outline") else QColor()
    if not outline.isValid():
        if body.lightness() > 205:
            outline = body.darker(320)
        elif body.lightness() > 70:
            outline = body.darker(195)
        else:
            outline = QColor("#17131a")
    return {
        "body": body,
        "light": _color(skin.get("body_light"), body.lighter(113).name()),
        "dark": body_dark,
        "belly": _color(skin.get("belly"), "#fff1dc"),
        "muzzle": _color(skin.get("muzzle"), "#fff6e8"),
        "stripe": _color(skin.get("stripe"), body.darker(135).name()),
        "ear": _color(skin.get("ear_inner"), "#ff9fb4"),
        "nose": _color(skin.get("nose"), "#ff8aa1"),
        "blush": _color(skin.get("blush"), "#ff9db2"),
        "iris": _color(skin.get("iris"), "#6b4f3a"),
        "pupil": _color(skin.get("pupil"), "#241d22"),
        "shine": _color(skin.get("eye_shine"), "#ffffff"),
        "whisker": _color(skin.get("whisker"), "#8a6a58"),
        "outline": outline,
        "paw": _color(skin.get("paw"), "") if skin.get("paw") else None,
        "collar": _color(skin.get("collar"), "") if skin.get("collar") else None,
        "bell": _color(skin.get("bell"), "#ffd166"),
        "accent1": _color(skin.get("accent1"), "#f0f0f0"),
        "accent2": _color(skin.get("accent2"), "#3f3a3f"),
        "tail_tip": _color(skin.get("tail_tip"), "") if skin.get("tail_tip") else None,
        "zzz": QColor("#8792a8"),
    }


# ---------------------------------------------------------------------- canvas
class _Grid:
    """A raw RGBA pixel buffer."""

    __slots__ = ("w", "h", "px")

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.px: list[list[QColor | None]] = [[None] * w for _ in range(h)]

    def get(self, x: int, y: int) -> QColor | None:
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.px[y][x]
        return None

    def set(self, x: int, y: int, color: QColor | None) -> None:
        if color is not None and 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = color

    def rect(self, x: int, y: int, w: int, h: int, color: QColor) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, color)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color: QColor) -> None:
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                dx = (x + 0.5 - cx) / max(rx, 0.01)
                dy = (y + 0.5 - cy) / max(ry, 0.01)
                if dx * dx + dy * dy <= 1.0:
                    self.set(x, y, color)

    def clipped_ellipse(
        self, cx: float, cy: float, rx: float, ry: float, color: QColor
    ) -> None:
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                dx = (x + 0.5 - cx) / max(rx, 0.01)
                dy = (y + 0.5 - cy) / max(ry, 0.01)
                if dx * dx + dy * dy <= 1.0 and self.get(x, y) is not None:
                    self.set(x, y, color)

    def line(self, x0: int, y0: int, x1: int, y1: int, color: QColor) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            self.set(x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            err2 = 2 * err
            if err2 >= dy:
                err += dy
                x0 += sx
            if err2 <= dx:
                err += dx
                y0 += sy

    def polygon(self, points: list[tuple[float, float]], color: QColor) -> None:
        if not points:
            return
        ys = [p[1] for p in points]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            row = y + 0.5
            crossings: list[float] = []
            for index in range(len(points)):
                x0, y0 = points[index]
                x1, y1 = points[(index + 1) % len(points)]
                if (y0 <= row < y1) or (y1 <= row < y0):
                    t = (row - y0) / (y1 - y0)
                    crossings.append(x0 + t * (x1 - x0))
            crossings.sort()
            for index in range(0, len(crossings) - 1, 2):
                left = int(math.ceil(crossings[index] - 0.5))
                right = int(math.floor(crossings[index + 1] - 0.5))
                for x in range(left, right + 1):
                    self.set(x, y, color)

    def outline(self, color: QColor) -> None:
        filled = [[self.px[y][x] is not None for x in range(self.w)] for y in range(self.h)]
        for y in range(self.h):
            for x in range(self.w):
                if filled[y][x]:
                    continue
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < self.w and 0 <= ny < self.h and filled[ny][nx]:
                        self.set(x, y, color)
                        break

    def to_image(self) -> QImage:
        image = QImage(self.w, self.h, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        for y in range(self.h):
            for x in range(self.w):
                color = self.px[y][x]
                if color is not None:
                    image.setPixelColor(x, y, color)
        return image


class PixelCanvas:
    """Draws in the 40-unit design space onto an ``n × n`` pixel grid."""

    def __init__(self, rows: int) -> None:
        self.rows = rows
        self.k = rows / BASE
        self.grid = _Grid(rows, rows)

    # -- coordinate conversion ------------------------------------------------
    def _x(self, x: float) -> int:
        return int(round(x * self.k))

    def _w(self, value: float) -> int:
        return max(1, int(round(value * self.k)))

    # -- primitives -----------------------------------------------------------
    def set(self, x: float, y: float, color: QColor | None) -> None:
        self.grid.set(self._x(x), self._x(y), color)

    def get(self, x: float, y: float) -> QColor | None:
        return self.grid.get(self._x(x), self._x(y))

    def rect(self, x: float, y: float, w: float, h: float, color: QColor) -> None:
        self.grid.rect(self._x(x), self._x(y), self._w(w), self._w(h), color)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color: QColor) -> None:
        self.grid.ellipse(cx * self.k, cy * self.k, rx * self.k, ry * self.k, color)

    def clipped_ellipse(
        self, cx: float, cy: float, rx: float, ry: float, color: QColor
    ) -> None:
        self.grid.clipped_ellipse(cx * self.k, cy * self.k, rx * self.k, ry * self.k, color)

    def line(self, x0: float, y0: float, x1: float, y1: float, color: QColor) -> None:
        self.grid.line(self._x(x0), self._x(y0), self._x(x1), self._x(y1), color)

    def stroke(
        self,
        points: list[tuple[float, float]],
        radius_start: float,
        radius_end: float,
        color: QColor,
    ) -> None:
        """Draw a smooth tapered stroke through ``points`` (no visible blobs)."""
        if len(points) < 2:
            return
        lengths = []
        total = 0.0
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            length = math.hypot(x1 - x0, y1 - y0)
            lengths.append(length)
            total += length
        if total <= 0:
            return
        walked = 0.0
        for (x0, y0), (x1, y1), length in zip(points, points[1:], lengths):
            steps = max(1, int(round(length / 0.6)))
            for index in range(steps + 1):
                t = index / steps
                x = x0 + (x1 - x0) * t
                y = y0 + (y1 - y0) * t
                radius = radius_start + (radius_end - radius_start) * (
                    (walked + length * t) / total
                )
                self.ellipse(x, y, radius, radius * 0.92, color)
            walked += length

    def polygon(self, points: list[tuple[float, float]], color: QColor) -> None:
        self.grid.polygon([(x * self.k, y * self.k) for x, y in points], color)

    def outline(self, color: QColor) -> None:
        self.grid.outline(color)

    def shade(self, rule) -> None:
        """Colour every filled pixel; ``rule(x, y, current)`` returns a colour."""
        for ty in range(self.rows):
            for tx in range(self.rows):
                current = self.grid.px[ty][tx]
                if current is None:
                    continue
                x = (tx + 0.5) / self.k
                y = (ty + 0.5) / self.k
                color = rule(x, y, current)
                if color is not None:
                    self.grid.px[ty][tx] = color

    def to_image(self) -> QImage:
        return self.grid.to_image()


# ------------------------------------------------------------------- drawings
def _tail(
    canvas: PixelCanvas,
    pal: dict[str, QColor],
    pattern: str,
    style: str,
    sway: int,
    sleep: bool,
) -> None:
    body = pal["accent2"] if pattern == "points" else pal["body"]
    if sleep:
        # Tail curled around the front of the sleeping loaf.
        points = [(8, 35), (12, 37.4), (18, 38.0), (24, 37.2), (28, 36.0)]
        canvas.stroke(points, 2.2, 1.5, body)
        if pal["tail_tip"] is not None:
            canvas.ellipse(8, 35, 1.9, 1.4, pal["tail_tip"])
        return

    if style == "upright":
        points = [(12, 33), (8, 29), (7, 24), (8, 19), (10, 16)]
    elif style == "straight":
        points = [(13, 33), (9, 31), (6, 27), (5, 22), (6, 18)]
    elif style == "fluffy":
        points = [(13, 34), (9.5, 36.8), (5.5, 35.5), (3.5, 31), (4.5, 26.5), (7.5, 25)]
    else:  # curly
        points = [(13, 35), (9.5, 37.3), (5.5, 36.2), (3.2, 32), (3.8, 27.5), (6.2, 25.2)]

    swayed = [(x + (sway if y < 30 else 0), y) for x, y in points]
    thickness = 2.8 if style == "fluffy" else 2.4
    canvas.stroke(swayed, thickness, 1.4, body)

    # A darker underside makes the tail read as a rounded cylinder.
    for x, y in swayed[1:5]:
        canvas.set(x, y + 1.7, pal["dark"])
    if pattern == "tabby":
        for x, y in swayed[1:5]:
            canvas.set(x, y - 1.2, pal["stripe"])
    elif pattern == "calico":
        for x, y in swayed[2:4]:
            canvas.set(x, y - 1.4, pal["accent2"])
    if pal["tail_tip"] is not None:
        tip_x, tip_y = swayed[-1]
        canvas.ellipse(tip_x, tip_y, 1.7, 1.5, pal["tail_tip"])


def _ears(
    canvas: PixelCanvas,
    pal: dict[str, QColor],
    pattern: str,
    style: str,
    twitch: int = 0,
) -> None:
    body = pal["accent2"] if pattern in ("mask", "points") else pal["body"]
    if style == "round":
        left = [(9, 14), (10, 8), (14, 5), (18, 8), (19, 13)]
        right = [(31, 14), (30, 8), (26, 5), (22, 8), (21, 13)]
        inner_left = [(11, 11.5), (12.2, 7.6), (14.6, 6.4), (16.8, 9.2)]
        inner_right = [(29, 11.5), (27.8, 7.6), (25.4, 6.4), (23.2, 9.2)]
    else:
        left = [(9, 14), (11.5, 2.5 + twitch), (18.5, 10.5)]
        right = [(31, 14), (28.5, 2.5 - twitch), (21.5, 10.5)]
        inner_left = [(11.4, 11.4), (12.8, 4.8 + twitch), (16.8, 9.8)]
        inner_right = [(28.6, 11.4), (27.2, 4.8 - twitch), (23.2, 9.8)]
    canvas.polygon(left, body)
    canvas.polygon(right, body)
    canvas.polygon(inner_left, pal["ear"])
    canvas.polygon(inner_right, pal["ear"])
    if style == "tufted":
        for x, y in ((11, 1.8), (10, 1.0), (29, 1.8), (30, 1.0)):
            canvas.set(x, y, pal["muzzle"])


def _head(
    canvas: PixelCanvas,
    pal: dict[str, QColor],
    pattern: str,
    ear_style: str,
    eye_style: str,
    bob: int,
    look_x: int,
    look_y: int,
    blink: bool,
) -> None:
    cy = 15.5 - bob
    body = pal["body"]
    _ears(canvas, pal, pattern, ear_style)
    canvas.ellipse(20, cy, 10.6, 9.8, body)

    def volume(x: float, y: float, current: QColor) -> QColor | None:
        dx = (x - 20) / 10.6
        dy = (y - cy) / 9.8
        d = dx * dx + dy * dy
        if d > 1.0:
            return None
        if d > 0.62 and dx + dy < -0.25:
            return pal["light"]
        if d > 0.88 and dx + dy > 0.25:
            return pal["dark"]
        return None

    canvas.shade(volume)

    if pattern == "tabby":
        # Three soft stripes on the forehead and two on each cheek.
        for x in (15, 20, 25):
            for y in range(int(cy) - 7, int(cy) - 4):
                canvas.set(x, y, pal["stripe"])
        for side in (-1, 1):
            for y in (cy + 1, cy + 4):
                for x in range(10, 12):
                    canvas.set(x if side < 0 else 39 - x, y, pal["stripe"])
    elif pattern == "calico":
        canvas.clipped_ellipse(26, cy - 4, 5.2, 3.8, pal["accent1"])
        canvas.clipped_ellipse(11, cy + 3, 3.0, 2.4, pal["accent2"])
    elif pattern == "spots":
        canvas.clipped_ellipse(26, cy - 4, 2.4, 2.0, pal["stripe"])
        canvas.clipped_ellipse(11, cy + 2, 1.7, 1.5, pal["stripe"])
    elif pattern == "mask":
        canvas.clipped_ellipse(20, cy - 2, 9.4, 4.6, pal["accent2"])
        canvas.clipped_ellipse(20, cy + 4.5, 5.4, 3.0, pal["muzzle"])
    elif pattern == "points":
        canvas.clipped_ellipse(20, cy - 2, 9.2, 4.4, pal["accent2"])
        canvas.clipped_ellipse(20, cy + 4.2, 5.2, 2.8, pal["muzzle"])
    elif pattern == "tuxedo":
        canvas.clipped_ellipse(20, cy + 4, 6.0, 4.0, pal["muzzle"])

    canvas.clipped_ellipse(20, cy + 5.4, 5.8, 3.2, pal["muzzle"])
    _face(canvas, pal, cy, eye_style, look_x, look_y, blink)


def _face(
    canvas: PixelCanvas,
    pal: dict[str, QColor],
    cy: int,
    eye_style: str,
    look_x: int,
    look_y: int,
    blink: bool,
) -> None:
    outline = pal["outline"]
    # Closed eyes need a light line on dark fur, otherwise they disappear.
    eye_line = outline if pal["body"].lightness() >= 100 else pal["whisker"]
    for side in (-1, 1):
        cx = 20 + side * 5.2
        ex = int(round(cx))
        ey = int(round(cy - 0.5))
        if blink or eye_style == "sleepy":
            # A gentle closed-eye arc, like a happy ^.
            canvas.set(ex - 2, ey + 1, eye_line)
            canvas.set(ex - 1, ey, eye_line)
            canvas.set(ex, ey - 1, eye_line)
            canvas.set(ex + 1, ey, eye_line)
            canvas.set(ex + 2, ey + 1, eye_line)
            continue

        # Big round eye: dark rim, iris ring, then a large friendly pupil.
        canvas.ellipse(cx, cy - 0.5, 2.8, 3.2, outline)
        canvas.ellipse(cx, cy - 0.5, 2.2, 2.7, pal["iris"])
        px = int(round(cx + max(-1, min(1, look_x))))
        py = int(round(cy - 0.5 + max(-1, min(1, look_y))))
        canvas.rect(px - 1, py - 1, 3, 4, pal["pupil"])
        canvas.set(px - 1, py - 2, pal["shine"])
        canvas.set(px - 1, py - 1, pal["shine"])
        if eye_style != "round":
            canvas.set(px + 1, py + 2, pal["shine"].darker(115))

    # Nose and a tiny w-shaped mouth in a soft brown.
    nose_y = cy + 3.5
    canvas.set(19, nose_y, pal["nose"])
    canvas.set(20, nose_y, pal["nose"])
    canvas.set(19, nose_y + 1, pal["nose"].darker(128))
    canvas.set(20, nose_y + 1, pal["nose"].darker(128))
    canvas.set(19, nose_y + 2, pal["whisker"])
    canvas.set(20, nose_y + 3, pal["whisker"])
    canvas.set(21, nose_y + 2, pal["whisker"])


def _details(canvas: PixelCanvas, pal: dict[str, QColor], cy: int) -> None:
    """Blush and whiskers, drawn after the silhouette outline."""
    for x in range(10, 12):
        canvas.set(x, cy + 5, pal["blush"])
        canvas.set(39 - x, cy + 5, pal["blush"])
        canvas.set(x, cy + 6, pal["blush"].darker(108))
        canvas.set(39 - x, cy + 6, pal["blush"].darker(108))

    # Two short whiskers per side, fanned out from the cheek.
    for side in (-1, 1):
        inner = 13.5 if side < 0 else 26.5
        outer = 8.5 if side < 0 else 31.5
        canvas.line(inner, cy + 2.5, outer, cy + 1.5, pal["whisker"])
        canvas.line(inner, cy + 5.0, outer + (0.6 if side < 0 else -0.6), cy + 6.0, pal["whisker"])


def _body(
    canvas: PixelCanvas,
    pal: dict[str, QColor],
    pattern: str,
    bob: int,
    leg_frame: int,
    walking: bool,
) -> None:
    body = pal["body"]
    cy = 30.8 - bob
    canvas.ellipse(20, cy, 8.4, 6.6, body)
    canvas.clipped_ellipse(20, cy + 1.0, 3.8, 4.6, pal["belly"])

    def volume(x: float, y: float, current: QColor) -> QColor | None:
        if current == pal["belly"]:
            return None
        if x >= 25.8 or (y >= 36 - bob and x >= 20):
            return pal["dark"]
        return None

    canvas.shade(volume)

    if pattern == "tabby":
        for side in (-1, 1):
            for y in (27 - bob, 30 - bob):
                for dx in (0, 1, 2):
                    x = 13 + dx if side < 0 else 26 - dx
                    canvas.set(x, y, pal["stripe"])
    elif pattern == "calico":
        canvas.clipped_ellipse(14, 29 - bob, 3.0, 2.2, pal["accent2"])
        canvas.clipped_ellipse(26, 33 - bob, 2.4, 1.9, pal["accent1"])
    elif pattern == "spots":
        canvas.clipped_ellipse(14, 28 - bob, 1.8, 1.5, pal["stripe"])
        canvas.clipped_ellipse(26, 32 - bob, 1.5, 1.3, pal["stripe"])

    if pattern in ("tuxedo", "mask", "points"):
        paw = pal["muzzle"]
    else:
        paw = pal["paw"] or pal["light"]
    if pattern == "points":
        paw = pal["accent2"]

    lift_left = 3 if walking and leg_frame in (1, 2) else 0
    lift_right = 3 if walking and leg_frame in (3, 0) else 0
    for cx, lift in ((16.6, lift_left), (23.4, lift_right)):
        canvas.ellipse(cx, 36.4 - bob - lift, 2.4, 1.7, paw)
        canvas.set(cx - 1, 37.2 - bob - lift, pal["outline"])
        canvas.set(cx + 1, 37.2 - bob - lift, pal["outline"])


def _collar(canvas: PixelCanvas, pal: dict[str, QColor]) -> None:
    collar = pal["collar"]
    if collar is None:
        return
    # A shallow necklace: lower in the middle of the chest than at the sides.
    for x in range(14, 27):
        y = 27 if 17 <= x <= 23 else 26
        canvas.set(x, y, collar)
    canvas.set(19, 27, pal["bell"])
    canvas.set(20, 27, pal["bell"])
    canvas.set(19, 28, pal["bell"].darker(135))
    canvas.set(20, 28, pal["bell"].darker(120))


def _rim_light(canvas: PixelCanvas, color: QColor) -> None:
    """Noir skins skip the dark outline and get a light top/left rim instead."""
    filled = [
        [canvas.grid.px[y][x] is not None for x in range(canvas.rows)]
        for y in range(canvas.rows)
    ]
    for y in range(canvas.rows):
        for x in range(canvas.rows):
            if not filled[y][x]:
                continue
            if (x > 0 and not filled[y][x - 1]) or (y > 0 and not filled[y - 1][x]):
                canvas.grid.px[y][x] = color


def _sleep_canvas(
    rows: int,
    pal: dict[str, QColor],
    pattern: str,
    ear_style: str,
    frame: int,
    noir: bool = False,
) -> PixelCanvas:
    canvas = PixelCanvas(rows)
    bob = frame % 2
    body = pal["body"]

    # Tail curled around the front of the body.
    _tail(canvas, pal, pattern, "curly", 0, sleep=True)

    # Loaf-shaped body.
    canvas.ellipse(16.5, 32, 11.2, 5.8, body)

    def body_volume(x: float, y: float, current: QColor) -> QColor | None:
        if x >= 25 or y >= 37:
            return pal["dark"]
        return None

    canvas.shade(body_volume)

    if pattern == "tabby":
        for x in (11, 15, 21):
            for y in (28, 29):
                canvas.set(x, y, pal["stripe"])
    elif pattern == "calico":
        canvas.clipped_ellipse(11, 30, 3.0, 2.2, pal["accent1"])
        canvas.clipped_ellipse(23, 34, 2.6, 2.0, pal["accent2"])

    # Head resting on the right, ears tucked back.
    ear_body = pal["accent2"] if pattern in ("mask", "points") else pal["body"]
    if ear_style == "round":
        left = [(22, 26), (24, 20), (28, 24)]
        right = [(33, 26), (31, 20), (27, 24)]
    else:
        left = [(22, 26), (24, 19), (29, 24)]
        right = [(33, 26), (31, 19), (26, 24)]
    canvas.polygon(left, ear_body)
    canvas.polygon(right, ear_body)

    head_cy = 28.5 + bob * 0.3
    canvas.ellipse(27, head_cy, 7.0, 5.9, body)

    def head_volume(x: float, y: float, current: QColor) -> QColor | None:
        dx = (x - 27) / 7.0
        dy = (y - head_cy) / 5.9
        d = dx * dx + dy * dy
        if d > 1.0:
            return None
        if d > 0.55 and dx + dy < -0.35:
            return pal["light"]
        if d > 0.55 and dx + dy > 0.25:
            return pal["dark"]
        return None

    canvas.shade(head_volume)

    if pattern in ("mask", "points"):
        canvas.clipped_ellipse(27, head_cy - 1.5, 6.2, 3.0, pal["accent2"])
    canvas.clipped_ellipse(27.5, head_cy + 2.0, 3.6, 2.2, pal["muzzle"])

    # Closed eyes, a small nose and a couple of whiskers.
    eye_line = pal["outline"] if body.lightness() >= 100 else pal["whisker"]
    for cx in (24, 30):
        canvas.set(cx - 1, head_cy - 0.5, eye_line)
        canvas.set(cx, head_cy + 0.5, eye_line)
        canvas.set(cx + 1, head_cy - 0.5, eye_line)
    canvas.set(26, head_cy + 2, pal["nose"])
    canvas.set(27, head_cy + 2, pal["nose"])

    if noir:
        _rim_light(canvas, pal["light"])
    canvas.outline(pal["outline"])

    # A one-pixel crease separates the resting head from the body.
    for x, y in ((20, 29), (20, 30), (21, 31), (21, 32), (22, 33)):
        canvas.set(x, y, pal["outline"])
    for side in (-1, 1):
        start = 24 if side < 0 else 31
        end = 19 if side < 0 else 36
        canvas.line(start, head_cy + 2, end, head_cy + 1, pal["whisker"])
        canvas.line(start, head_cy + 4, end, head_cy + 5, pal["whisker"])
    return canvas


def _sit_canvas(
    rows: int,
    pal: dict[str, QColor],
    pattern: str,
    ear_style: str,
    eye_style: str,
    tail_style: str,
    bob: int,
    tail_sway: int,
    blink: bool,
    look_x: int,
    look_y: int,
    walking: bool,
    leg_frame: int,
    noir: bool = False,
) -> PixelCanvas:
    canvas = PixelCanvas(rows)
    _tail(canvas, pal, pattern, tail_style, tail_sway, sleep=False)
    _body(canvas, pal, pattern, bob, leg_frame, walking)
    _collar(canvas, pal)
    _head(canvas, pal, pattern, ear_style, eye_style, bob, look_x, look_y, blink)
    if noir:
        _rim_light(canvas, pal["light"])
    canvas.outline(pal["outline"])
    _details(canvas, pal, 16 - bob)
    return canvas


class CatPainter:
    """Pixel-art cat renderer (same API as the old vector painter)."""

    def __init__(self, skin: dict, show_shadow: bool = True) -> None:
        self.skin = skin
        self.show_shadow = show_shadow
        self._pal = _palette(skin)
        self._pattern = str(skin.get("pattern") or "none")
        self._ear_style = str(skin.get("ear_style") or "pointy")
        self._eye_style = str(skin.get("eye_style") or "sparkle")
        self._tail_style = str(skin.get("tail_style") or "curly")
        style = str(skin.get("style") or "smooth")
        default_rows = {"pixel": 28, "pixel-hd": 40, "pixel-noir": 32}.get(style, 40)
        self._rows = max(26, min(64, int(skin.get("pixel_rows") or default_rows)))
        self._noir = style == "pixel-noir"
        self.is_pixel = True
        self._skin_scale = max(0.7, min(1.35, float(skin.get("size_scale") or 1.0)))
        self._frames: dict[tuple, QImage] = {}
        self._flipped: dict[tuple, QImage] = {}
        self._shadow: QPixmap | None = None

    # ------------------------------------------------------------------ helpers
    def _scale(self, size: float) -> int:
        return max(1, int(round(size * self._skin_scale / self._rows)))

    def bounds(self, size: float) -> QRectF:
        scale = self._scale(size)
        return QRectF(
            -self._rows * scale / 2,
            -FEET_ROW / BASE * self._rows * scale,
            self._rows * scale,
            (self._rows + 8) * scale,
        )

    def _frame(self, key: tuple, builder) -> QImage:
        image = self._frames.get(key)
        if image is None:
            image = builder().to_image()
            self._frames[key] = image
        return image

    def _shadow_pixmap(self) -> QPixmap:
        if self._shadow is not None:
            return self._shadow
        grid = _Grid(30, 6)
        grid.ellipse(15, 3, 13, 2.4, QColor(28, 20, 30, 70))
        grid.ellipse(15, 2.2, 9, 1.4, QColor(28, 20, 30, 95))
        self._shadow = QPixmap.fromImage(grid.to_image())
        return self._shadow

    # --------------------------------------------------------------------- draw
    def draw(self, painter: QPainter, anchor: QPointF, size: float, pose: Pose) -> None:
        scale = self._scale(size)
        if scale <= 0:
            return
        rows = self._rows
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        if self.show_shadow:
            shadow = self._shadow_pixmap()
            sw = rows * scale * 0.62
            sh = rows * scale * 0.10
            painter.drawPixmap(
                QRectF(anchor.x() - sw / 2, anchor.y() - sh / 2 + scale, sw, sh),
                shadow,
                QRectF(shadow.rect()),
            )

        sleeping = pose.sleep > 0.55
        if sleeping:
            frame = int(pose.time / 1.4) % 2
            key = ("sleep", frame, pose.facing)
            image = self._frame(
                key,
                lambda: _sleep_canvas(
                    rows, self._pal, self._pattern, self._ear_style, frame,
                    self._noir,
                ),
            )
        else:
            walking = pose.speed > 0.18 or pose.walk_amp > 0.25
            if walking:
                leg_frame = int(pose.walk_phase / (math.pi / 2)) % 4
                bob = 1 if leg_frame in (1, 3) else 0
                sway = 1 if leg_frame in (0, 1) else -1
            else:
                leg_frame = 0
                bob = 1 if (int(pose.time / 1.15) % 2) else 0
                sway = int(round(math.sin(pose.tail_phase) * 1.2))
            blink = pose.blink > 0.35
            look_x = int(round(max(-1.0, min(1.0, pose.look_x))))
            look_y = int(round(max(-1.0, min(1.0, pose.look_y * 1.4))))
            key = (
                "sit",
                bob,
                sway,
                blink,
                look_x,
                look_y,
                walking,
                leg_frame,
                pose.facing,
            )
            image = self._frame(
                key,
                lambda: _sit_canvas(
                    rows,
                    self._pal,
                    self._pattern,
                    self._ear_style,
                    self._eye_style,
                    self._tail_style,
                    bob,
                    sway,
                    blink,
                    look_x,
                    look_y,
                    walking,
                    leg_frame,
                    self._noir,
                ),
            )

        if pose.facing < 0:
            # Mirroring allocates a new image, so keep the flipped copy next to
            # the original instead of building it on every frame.
            flipped = self._flipped.get(key)
            if flipped is None:
                flipped = image.mirrored(True, False)
                self._flipped[key] = flipped
            image = flipped

        target = QRectF(
            anchor.x() - rows * scale / 2,
            anchor.y() - FEET_ROW / BASE * rows * scale,
            rows * scale,
            rows * scale,
        )
        painter.drawImage(target, image)

        if sleeping:
            self._draw_zzz(painter, anchor, rows, scale, pose)
        painter.restore()

    def _draw_zzz(
        self, painter: QPainter, anchor: QPointF, rows: int, scale: int, pose: Pose
    ) -> None:
        z_pixels = ((0, 0), (1, 0), (2, 0), (1, 1), (0, 2), (1, 2), (2, 2))
        height = rows * scale
        base_x = anchor.x() + height * 0.20
        base_y = anchor.y() - height * 0.66
        for index in range(3):
            phase = (pose.time * 0.30 + index / 3.0) % 1.0
            alpha = int(210 * (1.0 - phase) * min(1.0, phase * 5.0))
            if alpha <= 8:
                continue
            color = QColor(self._pal["zzz"])
            color.setAlpha(alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            x = base_x + math.sin(phase * math.tau) * 2 * scale
            y = base_y - phase * height * 0.16
            for px, py in z_pixels:
                painter.drawRect(QRectF(x + px * scale, y + py * scale, scale, scale))


def draw_yarn_ball(
    painter: QPainter, center: QPointF, radius: float, spin: float
) -> None:
    """A small pixel-art ball of wool, drawn with hard pixel edges."""
    if radius <= 1:
        return
    pixel = max(1, int(round(radius / 6.5)))
    grid = 15
    half = grid / 2.0
    radius_grid = grid * 0.47
    base = QColor("#e0648a")
    light = QColor("#ff9fba")
    dark = QColor("#a83f60")
    outline = QColor("#4a2233")
    phase = int(spin) % 6
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(Qt.PenStyle.NoPen)
    left = center.x() - half * pixel
    top = center.y() - half * pixel
    for gy in range(grid):
        for gx in range(grid):
            dx = gx + 0.5 - half
            dy = gy + 0.5 - half
            distance = math.hypot(dx, dy)
            if distance > radius_grid:
                continue
            if distance > radius_grid - 1.0:
                color = outline
            else:
                band = (gx + gy * 2 + phase) % 6
                if band == 0:
                    color = light
                elif band == 3:
                    color = dark
                else:
                    color = base
            painter.fillRect(
                QRectF(left + gx * pixel, top + gy * pixel, pixel, pixel), color
            )
    # A couple of loose strands and a highlight keep it readable at small sizes.
    shine = QColor("#fff3f7")
    painter.fillRect(
        QRectF(left + 4 * pixel, top + 4 * pixel, pixel, pixel), shine
    )
    painter.fillRect(
        QRectF(left + 10 * pixel, top + 9 * pixel, pixel, pixel), dark
    )
    painter.restore()
