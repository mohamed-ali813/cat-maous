"""Screen layout helpers shared by the motion brain and the overlay."""

from __future__ import annotations

import math
import os
import random
import re
import shutil
import subprocess
from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRect
from PyQt6.QtGui import QGuiApplication

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_OUTPUT = re.compile(r"^Output:\s+\d+\s+(?P<name>\S+)")
_GEOMETRY = re.compile(r"^Geometry:\s+(?P<x>-?\d+),(?P<y>-?\d+)\s+(?P<w>\d+)x(?P<h>\d+)")
_SCALE = re.compile(r"^Scale:\s+(?P<scale>[0-9.]+)")


@dataclass(frozen=True)
class ScreenInfo:
    name: str
    rect: QRect
    dpr: float = 1.0


@dataclass(frozen=True)
class Layout:
    virtual: QRect
    screens: tuple[ScreenInfo, ...]

    @classmethod
    def from_qt(cls) -> "Layout":
        screens = tuple(
            ScreenInfo(screen.name(), screen.geometry(), float(screen.devicePixelRatio()))
            for screen in QGuiApplication.screens()
        )
        if not screens:
            return cls(QRect(0, 0, 1024, 768), (ScreenInfo("screen", QRect(0, 0, 1024, 768), 1.0),))
        virtual = QRect(screens[0].rect)
        for info in screens[1:]:
            virtual = virtual.united(info.rect)
        return cls(virtual, screens)

    @classmethod
    def from_payload(cls, payload: dict) -> "Layout | None":
        try:
            v = payload["virtual"]
            virtual = QRect(int(v["x"]), int(v["y"]), int(v["w"]), int(v["h"]))
            screens = []
            for item in payload["screens"]:
                screens.append(
                    ScreenInfo(
                        str(item.get("name") or "screen"),
                        QRect(int(item["x"]), int(item["y"]), int(item["w"]), int(item["h"])),
                        max(0.5, float(item.get("dpr") or 1.0)),
                    )
                )
        except (KeyError, TypeError, ValueError):
            return None
        if not screens:
            return None
        if virtual.width() <= 0 or virtual.height() <= 0:
            virtual = QRect(screens[0].rect)
            for info in screens[1:]:
                virtual = virtual.united(info.rect)
        return cls(virtual, tuple(screens))

    @classmethod
    def from_kscreen(cls) -> "Layout | None":
        """Read the layout from ``kscreen-doctor -o`` (works on Wayland)."""
        binary = shutil.which("kscreen-doctor")
        if not binary:
            return None
        # ``QT_QPA_PLATFORM=xcb`` (which we force for the overlay) makes
        # kscreen-doctor print nothing, so ask it to use its native platform.
        environment = os.environ.copy()
        environment.pop("QT_QPA_PLATFORM", None)
        try:
            completed = subprocess.run(
                [binary, "-o"],
                capture_output=True,
                text=True,
                timeout=6,
                check=False,
                env=environment,
            )
        except (OSError, subprocess.SubprocessError):
            return None

        screens: list[ScreenInfo] = []
        current: dict[str, object] | None = None
        enabled = True
        for raw_line in completed.stdout.splitlines():
            line = _ANSI.sub("", raw_line).strip()
            match = _OUTPUT.match(line)
            if match:
                if current is not None and enabled:
                    screens.append(_screen_from_block(current))
                current = {"name": match.group("name")}
                enabled = True
                continue
            if current is None:
                continue
            if line == "disabled":
                enabled = False
            match = _GEOMETRY.match(line)
            if match:
                current.update(
                    x=int(match.group("x")),
                    y=int(match.group("y")),
                    w=int(match.group("w")),
                    h=int(match.group("h")),
                )
            match = _SCALE.match(line)
            if match:
                try:
                    current["dpr"] = max(0.5, float(match.group("scale")))
                except ValueError:
                    pass
        if current is not None and enabled:
            screens.append(_screen_from_block(current))

        screens = [screen for screen in screens if screen is not None]
        if not screens:
            return None
        virtual = QRect(screens[0].rect)
        for info in screens[1:]:
            virtual = virtual.united(info.rect)
        return cls(virtual, tuple(screens))

    @property
    def max_scale(self) -> float:
        return max((info.dpr for info in self.screens), default=1.0)

    def compensation(self, point: QPointF) -> float:
        """Extra drawing scale so the cat looks equally big on every output.

        XWayland renders our overlay at the highest output scale and KWin
        downscales it for 1x outputs.  Drawing ``max_scale / screen_scale``
        bigger on those outputs keeps the physical size constant.
        """
        screen = self.screen_at(point)
        return max(1.0, self.max_scale / max(0.5, screen.dpr))

    def screen_at(self, point: QPointF) -> ScreenInfo:
        x, y = point.x(), point.y()
        for info in self.screens:
            if info.rect.left() <= x <= info.rect.right() and info.rect.top() <= y <= info.rect.bottom():
                return info
        return min(self.screens, key=lambda info: self._distance_to_rect(point, info.rect))

    def screen_named(self, name: str) -> ScreenInfo | None:
        return next((info for info in self.screens if info.name == name), None)

    @staticmethod
    def _distance_to_rect(point: QPointF, rect: QRect) -> float:
        dx = max(rect.left() - point.x(), 0.0, point.x() - rect.right())
        dy = max(rect.top() - point.y(), 0.0, point.y() - rect.bottom())
        return math.hypot(dx, dy)

    def clamp(self, point: QPointF, x_margin: float, top_margin: float, bottom_margin: float) -> QPointF:
        """Clamp a point into the screen it is on (or the nearest screen)."""
        info = self.screen_at(point)
        return clamp_to_rect(point, info.rect, x_margin, top_margin, bottom_margin)

    def inner_point(
        self,
        point: QPointF,
        x_margin: float,
        top_margin: float,
        bottom_margin: float,
    ) -> QPointF:
        return self.clamp(point, x_margin, top_margin, bottom_margin)

    def random_point(
        self,
        rng: random.Random,
        x_margin: float,
        top_margin: float,
        bottom_margin: float,
        current: QPointF | None = None,
        allow_other_screens: bool = True,
    ) -> QPointF:
        screens = list(self.screens)
        current_screen = self.screen_at(current) if current is not None else None
        if current_screen is not None and allow_other_screens and len(screens) > 1:
            # Prefer staying on the current screen, but cross screens now and then.
            if rng.random() < 0.62:
                target = current_screen
            else:
                target = rng.choice([s for s in screens if s is not current_screen])
        elif current_screen is not None and not allow_other_screens:
            target = current_screen
        else:
            target = rng.choice(screens)

        left = target.rect.left() + x_margin
        right = target.rect.right() - x_margin
        top = target.rect.top() + top_margin
        bottom = target.rect.bottom() - bottom_margin
        if right <= left:
            left = right = target.rect.center().x()
        if bottom <= top:
            top = bottom = target.rect.center().y()

        # Feet mostly live in the lower part of the screen.  sqrt() biases the
        # distribution towards the bottom without ever excluding the top.
        u = rng.random() ** 0.62
        x = rng.uniform(left, right)
        y = top + (bottom - top) * (0.22 + 0.78 * u)
        return QPointF(x, y)


def _screen_from_block(block: dict) -> ScreenInfo | None:
    for key in ("x", "y", "w", "h"):
        if key not in block:
            return None
    return ScreenInfo(
        str(block["name"]),
        QRect(int(block["x"]), int(block["y"]), int(block["w"]), int(block["h"])),
        float(block.get("dpr", 1.0)),
    )


def clamp_to_rect(
    point: QPointF,
    rect: QRect,
    x_margin: float,
    top_margin: float,
    bottom_margin: float,
) -> QPointF:
    left = rect.left() + x_margin
    right = rect.right() - x_margin
    top = rect.top() + top_margin
    bottom = rect.bottom() - bottom_margin
    if right <= left:
        left = right = (rect.left() + rect.right()) / 2.0
    if bottom <= top:
        top = bottom = (rect.top() + rect.bottom()) / 2.0
    return QPointF(
        max(left, min(right, point.x())),
        max(top, min(bottom, point.y())),
    )
