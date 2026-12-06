"""Pixel-art cat sprites for the Android build.

The desktop cat is painted with Qt; Android has no PyQt6, so this module keeps
the *same idea* (a real pixel grid, chibi proportions, one-pixel outline) in
plain Python.  It turns a pose into a list of coloured rectangles which Kivy
draws on its canvas, and it can also render a PNG for tests and previews.

Everything is drawn in a 40-unit design space and snapped to an ``rows × rows``
grid, exactly like ``catmaous/pixel_art.py`` on the desktop.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from typing import Iterable

BASE = 40.0
FEET_ROW = 38.0

Color = tuple[int, int, int]
Cell = Color | None


# --------------------------------------------------------------------- colours
def parse_hex(value: str | None, fallback: Color) -> Color:
    text = (value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6:
        return fallback
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError:
        return fallback


def _scale(color: Color, factor: float) -> Color:
    return tuple(max(0, min(255, int(round(channel * factor)))) for channel in color)  # type: ignore[return-value]


def darken(color: Color, factor: float = 0.8) -> Color:
    return _scale(color, factor)


def lighten(color: Color, factor: float = 1.15) -> Color:
    return tuple(
        max(0, min(255, int(round(channel + (255 - channel) * (factor - 1.0)))))
        for channel in color
    )  # type: ignore[return-value]


def _luminance(color: Color) -> float:
    r, g, b = color
    return 0.299 * r + 0.587 * g + 0.114 * b


SKIN_DEFAULTS: dict[str, object] = {
    "body": "#f6b26b",
    "body_dark": "",
    "body_light": "",
    "belly": "#fff1dc",
    "muzzle": "#fff6e8",
    "stripe": "",
    "ear_inner": "#ff9fb4",
    "nose": "#ff8aa1",
    "blush": "#ff9db2",
    "iris": "#6b4f3a",
    "pupil": "#2a2026",
    "eye_shine": "#ffffff",
    "paw": "",
    "tail_tip": "",
    "collar": "",
    "bell": "#ffd166",
    "whisker": "#8a6a58",
    "outline": "",
    "pattern": "tabby",
    "accent1": "#f0f0f0",
    "accent2": "#3f3a3f",
    "ear_style": "pointy",
    "eye_style": "sparkle",
    "tail_style": "curly",
    "size_scale": 1.0,
}


def palette(skin: dict) -> dict[str, Color | None]:
    body = parse_hex(str(skin.get("body") or ""), (246, 178, 107))
    outline_text = str(skin.get("outline") or "")
    if outline_text:
        outline = parse_hex(outline_text, darken(body, 0.55))
    elif _luminance(body) > 190:
        outline = darken(body, 0.42)
    else:
        outline = darken(body, 0.58)
    paw = str(skin.get("paw") or "")
    tail_tip = str(skin.get("tail_tip") or "")
    collar = str(skin.get("collar") or "")
    return {
        "body": body,
        "light": parse_hex(str(skin.get("body_light") or ""), lighten(body, 1.12)),
        "dark": parse_hex(str(skin.get("body_dark") or ""), darken(body, 0.86)),
        "belly": parse_hex(str(skin.get("belly") or ""), (255, 241, 220)),
        "muzzle": parse_hex(str(skin.get("muzzle") or ""), (255, 246, 232)),
        "stripe": parse_hex(str(skin.get("stripe") or ""), darken(body, 0.72)),
        "ear": parse_hex(str(skin.get("ear_inner") or ""), (255, 159, 180)),
        "nose": parse_hex(str(skin.get("nose") or ""), (255, 138, 161)),
        "blush": parse_hex(str(skin.get("blush") or ""), (255, 157, 178)),
        "iris": parse_hex(str(skin.get("iris") or ""), (107, 79, 58)),
        "pupil": parse_hex(str(skin.get("pupil") or ""), (42, 32, 38)),
        "shine": parse_hex(str(skin.get("eye_shine") or ""), (255, 255, 255)),
        "whisker": parse_hex(str(skin.get("whisker") or ""), (138, 106, 88)),
        "outline": outline,
        "paw": parse_hex(paw, lighten(body, 1.08)) if paw else None,
        "tail_tip": parse_hex(tail_tip, darken(body, 0.7)) if tail_tip else None,
        "collar": parse_hex(collar, (233, 90, 100)) if collar else None,
        "bell": parse_hex(str(skin.get("bell") or ""), (255, 209, 102)),
        "accent1": parse_hex(str(skin.get("accent1") or ""), (240, 240, 240)),
        "accent2": parse_hex(str(skin.get("accent2") or ""), (63, 58, 63)),
        "zzz": (135, 146, 168),
    }


# ------------------------------------------------------------------------ grid
class Grid:
    """A small RGBA-ish pixel buffer: ``None`` means transparent."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.cells: list[list[Cell]] = [[None] * size for _ in range(size)]

    def get(self, x: int, y: int) -> Cell:
        if 0 <= x < self.size and 0 <= y < self.size:
            return self.cells[y][x]
        return None

    def set(self, x: int, y: int, color: Cell) -> None:
        if color is not None and 0 <= x < self.size and 0 <= y < self.size:
            self.cells[y][x] = color

    def rect(self, x: int, y: int, w: int, h: int, color: Color) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.set(xx, yy, color)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color: Color, clipped: bool = False) -> None:
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                dx = (x + 0.5 - cx) / max(rx, 0.01)
                dy = (y + 0.5 - cy) / max(ry, 0.01)
                if dx * dx + dy * dy <= 1.0 and (not clipped or self.get(x, y) is not None):
                    self.set(x, y, color)

    def line(self, x0: int, y0: int, x1: int, y1: int, color: Color) -> None:
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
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

    def polygon(self, points: Iterable[tuple[float, float]], color: Color) -> None:
        points = list(points)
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

    def outline(self, color: Color) -> None:
        filled = [[cell is not None for cell in row] for row in self.cells]
        for y in range(self.size):
            for x in range(self.size):
                if filled[y][x]:
                    continue
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < self.size and 0 <= ny < self.size and filled[ny][nx]:
                        self.set(x, y, color)
                        break


class Canvas:
    """Draws in the 40-unit design space onto an ``rows × rows`` grid."""

    def __init__(self, rows: int) -> None:
        self.rows = rows
        self.k = rows / BASE
        self.grid = Grid(rows)

    def set(self, x: float, y: float, color: Cell) -> None:
        self.grid.set(int(round(x * self.k)), int(round(y * self.k)), color)

    def rect(self, x: float, y: float, w: float, h: float, color: Color) -> None:
        self.grid.rect(
            int(round(x * self.k)),
            int(round(y * self.k)),
            max(1, int(round(w * self.k))),
            max(1, int(round(h * self.k))),
            color,
        )

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color: Color) -> None:
        self.grid.ellipse(cx * self.k, cy * self.k, rx * self.k, ry * self.k, color)

    def clipped_ellipse(self, cx: float, cy: float, rx: float, ry: float, color: Color) -> None:
        self.grid.ellipse(cx * self.k, cy * self.k, rx * self.k, ry * self.k, color, clipped=True)

    def line(self, x0: float, y0: float, x1: float, y1: float, color: Color) -> None:
        self.grid.line(
            int(round(x0 * self.k)),
            int(round(y0 * self.k)),
            int(round(x1 * self.k)),
            int(round(y1 * self.k)),
            color,
        )

    def polygon(self, points: Iterable[tuple[float, float]], color: Color) -> None:
        self.grid.polygon([(x * self.k, y * self.k) for x, y in points], color)

    def stroke(self, points: list[tuple[float, float]], start: float, end: float, color: Color) -> None:
        if len(points) < 2:
            return
        lengths = [math.hypot(x1 - x0, y1 - y0) for (x0, y0), (x1, y1) in zip(points, points[1:])]
        total = sum(lengths)
        if total <= 0:
            return
        walked = 0.0
        for (x0, y0), (x1, y1), length in zip(points, points[1:], lengths):
            steps = max(1, int(round(length / 0.7)))
            for index in range(steps + 1):
                t = index / steps
                radius = start + (end - start) * ((walked + length * t) / total)
                self.ellipse(
                    x0 + (x1 - x0) * t,
                    y0 + (y1 - y0) * t,
                    radius,
                    radius * 0.92,
                    color,
                )
            walked += length

    def outline(self, color: Color) -> None:
        self.grid.outline(color)

    def shade(self, rule) -> None:
        for ty in range(self.rows):
            for tx in range(self.rows):
                current = self.grid.cells[ty][tx]
                if current is None:
                    continue
                x = (tx + 0.5) / self.k
                y = (ty + 0.5) / self.k
                color = rule(x, y, current)
                if color is not None:
                    self.grid.cells[ty][tx] = color

    # ------------------------------------------------------------------ output
    def to_rects(self) -> list[tuple[int, int, int, Color]]:
        """Merge horizontal runs of equal pixels into rectangles."""
        rects: list[tuple[int, int, int, Color]] = []
        for y, row in enumerate(self.grid.cells):
            x = 0
            while x < self.rows:
                color = row[x]
                if color is None:
                    x += 1
                    continue
                start = x
                while x < self.rows and row[x] == color:
                    x += 1
                rects.append((start, y, x - start, color))
        return rects

    def to_png(self, path: str, cell: int = 8) -> None:
        margin = cell
        width = height = self.rows * cell + margin * 2
        pixels = [[(247, 239, 230, 255)] * width for _ in range(height)]
        for y in range(self.rows):
            for x in range(self.rows):
                color = self.grid.cells[y][x]
                if color is None:
                    continue
                for dy in range(cell):
                    row = pixels[margin + y * cell + dy]
                    for dx in range(cell):
                        row[margin + x * cell + dx] = (*color, 255)
        _write_png(path, width, height, pixels)


def _write_png(path: str, width: int, height: int, pixels: list[list[tuple[int, int, int, int]]]) -> None:
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for r, g, b, a in row:
            raw.extend((r, g, b, a))

    def chunk(tag: bytes, data: bytes) -> bytes:
        import struct

        payload = tag + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    import struct

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", header))
        handle.write(chunk(b"IDAT", zlib.compress(bytes(raw), 9)))
        handle.write(chunk(b"IEND", b""))


# ---------------------------------------------------------------------- sprites
@dataclass
class Pose:
    """Everything that changes the drawing."""

    time: float = 0.0
    facing: int = 1
    walking: bool = False
    leg_frame: int = 0
    bob: int = 0
    sway: int = 0
    blink: bool = False
    look_x: int = 0
    look_y: int = 0
    sleep: bool = False
    happy: bool = False
    startled: bool = False


def _tail(canvas: Canvas, pal: dict, pattern: str, style: str, sway: int, sleep: bool) -> None:
    body = pal["accent2"] if pattern == "points" else pal["body"]
    if sleep:
        points = [(8, 35), (12, 37.4), (18, 38), (24, 37.2), (28, 36)]
        canvas.stroke(points, 2.2, 1.5, body)
        if pal["tail_tip"]:
            canvas.ellipse(8, 35, 1.9, 1.4, pal["tail_tip"])
        return

    if style == "upright":
        points = [(12, 33), (8, 29), (7, 24), (8, 19), (10, 16)]
    elif style == "straight":
        points = [(13, 33), (9, 31), (6, 27), (5, 22), (6, 18)]
    elif style == "fluffy":
        points = [(13, 34), (9.5, 36.8), (5.5, 35.5), (3.5, 31), (4.5, 26.5), (7.5, 25)]
    else:
        points = [(13, 35), (9.5, 37.3), (5.5, 36.2), (3.2, 32), (3.8, 27.5), (6.2, 25.2)]

    swayed = [(x + (sway if y < 30 else 0), y) for x, y in points]
    canvas.stroke(swayed, 2.8 if style == "fluffy" else 2.4, 1.4, body)
    for x, y in swayed[1:5]:
        canvas.set(x, y + 1.7, pal["dark"])
    if pattern == "tabby":
        for x, y in swayed[1:5]:
            canvas.set(x, y - 1.2, pal["stripe"])
    elif pattern == "calico":
        for x, y in swayed[2:4]:
            canvas.set(x, y - 1.4, pal["accent2"])
    if pal["tail_tip"]:
        canvas.ellipse(swayed[-1][0], swayed[-1][1], 1.7, 1.5, pal["tail_tip"])


def _ears(canvas: Canvas, pal: dict, pattern: str, style: str, twitch: int = 0) -> None:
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


def _face(canvas: Canvas, pal: dict, cy: float, eye_style: str, look_x: int, look_y: int, closed: bool) -> None:
    outline = pal["outline"]
    eye_line = outline if _luminance(pal["body"]) >= 100 else pal["whisker"]
    for side in (-1, 1):
        cx = 20 + side * 5.2
        ex, ey = int(round(cx)), int(round(cy - 0.5))
        if closed or eye_style == "sleepy":
            canvas.set(ex - 2, ey + 1, eye_line)
            canvas.set(ex - 1, ey, eye_line)
            canvas.set(ex, ey - 1, eye_line)
            canvas.set(ex + 1, ey, eye_line)
            canvas.set(ex + 2, ey + 1, eye_line)
            continue

        canvas.ellipse(cx, cy - 0.5, 2.8, 3.2, outline)
        canvas.ellipse(cx, cy - 0.5, 2.2, 2.7, pal["iris"])
        px = int(round(cx + max(-1, min(1, look_x))))
        py = int(round(cy - 0.5 + max(-1, min(1, look_y))))
        canvas.rect(px - 1, py - 1, 3, 4, pal["pupil"])
        canvas.set(px - 1, py - 2, pal["shine"])
        canvas.set(px - 1, py - 1, pal["shine"])
        if eye_style != "round":
            canvas.set(px + 1, py + 2, darken(pal["shine"], 0.87))

    nose_y = cy + 3.5
    canvas.set(19, nose_y, pal["nose"])
    canvas.set(20, nose_y, pal["nose"])
    canvas.set(19, nose_y + 1, darken(pal["nose"], 0.9))
    canvas.set(20, nose_y + 1, darken(pal["nose"], 0.9))
    canvas.set(19, nose_y + 2, pal["whisker"])
    canvas.set(20, nose_y + 3, pal["whisker"])
    canvas.set(21, nose_y + 2, pal["whisker"])


def _head(canvas: Canvas, pal: dict, pattern: str, ear_style: str, eye_style: str, bob: int, pose: Pose) -> None:
    cy = 15.5 - bob
    _ears(canvas, pal, pattern, ear_style)
    canvas.ellipse(20, cy, 10.6, 9.8, pal["body"])

    def volume(x: float, y: float, current) -> Cell:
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
    elif pattern in ("mask", "points"):
        canvas.clipped_ellipse(20, cy - 2, 9.4, 4.6, pal["accent2"])
        canvas.clipped_ellipse(20, cy + 4.5, 5.4, 3.0, pal["muzzle"])
    elif pattern == "tuxedo":
        canvas.clipped_ellipse(20, cy + 4, 6.0, 4.0, pal["muzzle"])

    canvas.clipped_ellipse(20, cy + 5.4, 5.8, 3.2, pal["muzzle"])
    closed = pose.blink or pose.happy or pose.sleep
    _face(canvas, pal, cy, eye_style, pose.look_x, pose.look_y, closed)


def _body(canvas: Canvas, pal: dict, pattern: str, pose: Pose) -> None:
    bob = pose.bob
    cy = 30.8 - bob
    canvas.ellipse(20, cy, 8.4, 6.6, pal["body"])
    canvas.clipped_ellipse(20, cy + 1.0, 3.8, 4.6, pal["belly"])

    def volume(x: float, y: float, current) -> Cell:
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
                    canvas.set(13 + dx if side < 0 else 26 - dx, y, pal["stripe"])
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

    lift_left = 3 if pose.walking and pose.leg_frame in (1, 2) else 0
    lift_right = 3 if pose.walking and pose.leg_frame in (3, 0) else 0
    for cx, lift in ((16.6, lift_left), (23.4, lift_right)):
        canvas.ellipse(cx, 36.4 - bob - lift, 2.4, 1.7, paw)
        canvas.set(cx - 1, 37.2 - bob - lift, pal["outline"])
        canvas.set(cx + 1, 37.2 - bob - lift, pal["outline"])


def _collar(canvas: Canvas, pal: dict) -> None:
    collar = pal["collar"]
    if collar is None:
        return
    for x in range(14, 27):
        canvas.set(x, 27 if 17 <= x <= 23 else 26, collar)
    canvas.set(19, 27, pal["bell"])
    canvas.set(20, 27, pal["bell"])
    canvas.set(19, 28, darken(pal["bell"], 0.9))
    canvas.set(20, 28, darken(pal["bell"], 0.86))


def _details(canvas: Canvas, pal: dict, cy: float) -> None:
    for x in range(10, 12):
        canvas.set(x, cy + 5, pal["blush"])
        canvas.set(39 - x, cy + 5, pal["blush"])
        canvas.set(x, cy + 6, darken(pal["blush"], 0.93))
        canvas.set(39 - x, cy + 6, darken(pal["blush"], 0.93))
    for side in (-1, 1):
        inner = 13.5 if side < 0 else 26.5
        outer = 8.5 if side < 0 else 31.5
        canvas.line(inner, cy + 2.5, outer, cy + 1.5, pal["whisker"])
        canvas.line(inner, cy + 5.0, outer + (0.6 if side < 0 else -0.6), cy + 6.0, pal["whisker"])


def _sleep_canvas(rows: int, pal: dict, pattern: str, ear_style: str, frame: int) -> Canvas:
    canvas = Canvas(rows)
    bob = frame % 2
    _tail(canvas, pal, pattern, "curly", 0, sleep=True)
    canvas.ellipse(16.5, 32, 11.2, 5.8, pal["body"])

    def body_volume(x: float, y: float, current) -> Cell:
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
    canvas.ellipse(27, head_cy, 7.0, 5.9, pal["body"])

    def head_volume(x: float, y: float, current) -> Cell:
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

    eye_line = pal["outline"] if _luminance(pal["body"]) >= 100 else pal["whisker"]
    for cx in (24, 30):
        canvas.set(cx - 1, head_cy - 0.5, eye_line)
        canvas.set(cx, head_cy + 0.5, eye_line)
        canvas.set(cx + 1, head_cy - 0.5, eye_line)
    canvas.set(26, head_cy + 2, pal["nose"])
    canvas.set(27, head_cy + 2, pal["nose"])

    canvas.outline(pal["outline"])
    for x, y in ((20, 29), (20, 30), (21, 31), (21, 32), (22, 33)):
        canvas.set(x, y, pal["outline"])
    for side in (-1, 1):
        start = 24 if side < 0 else 31
        end = 19 if side < 0 else 36
        canvas.line(start, head_cy + 2, end, head_cy + 1, pal["whisker"])
        canvas.line(start, head_cy + 4, end, head_cy + 5, pal["whisker"])
    return canvas


def _sit_canvas(rows: int, skin: dict, pal: dict, pose: Pose) -> Canvas:
    pattern = str(skin.get("pattern") or "none")
    ear_style = str(skin.get("ear_style") or "pointy")
    eye_style = str(skin.get("eye_style") or "sparkle")
    tail_style = str(skin.get("tail_style") or "curly")
    canvas = Canvas(rows)
    _tail(canvas, pal, pattern, tail_style, pose.sway, sleep=False)
    _body(canvas, pal, pattern, pose)
    _collar(canvas, pal)
    _head(canvas, pal, pattern, ear_style, eye_style, pose.bob, pose)
    canvas.outline(pal["outline"])
    _details(canvas, pal, 16 - pose.bob)
    return canvas


class SpriteCat:
    """Turns a skin + pose into drawable rectangles (and PNG previews)."""

    def __init__(self, skin: dict, rows: int = 30) -> None:
        self.skin = skin
        self.pal = palette(skin)
        self.rows = max(20, min(48, int(rows)))

    def canvas(self, pose: Pose) -> Canvas:
        if pose.sleep:
            return _sleep_canvas(self.rows, self.pal, str(self.skin.get("pattern") or "none"),
                                 str(self.skin.get("ear_style") or "pointy"), int(pose.time / 1.4) % 2)
        return _sit_canvas(self.rows, self.skin, self.pal, pose)

    def rects(self, pose: Pose) -> list[tuple[int, int, int, Color]]:
        rects = self.canvas(pose).to_rects()
        if pose.facing < 0:
            rects = [(self.rows - x - w, y, w, color) for x, y, w, color in rects]
        return rects

    def preview(self, pose: Pose, path: str, cell: int = 8) -> None:
        canvas = self.canvas(pose)
        if pose.facing < 0:
            for row in canvas.grid.cells:
                row.reverse()
        canvas.to_png(path, cell)
