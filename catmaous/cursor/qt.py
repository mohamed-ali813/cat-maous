"""Cursor tracking through Qt itself.

``QCursor.pos()`` reports the pointer in the same logical coordinates Qt uses
for windows, which is exactly what the overlay and the motion brain need.  That
makes this backend the right choice on Windows (and on any platform where no
better source exists); on X11 it is also the classic fallback.
"""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QCursor

from ..layout import Layout
from .base import CursorBackend


class QtCursorBackend(CursorBackend):
    name = "qt"

    def __init__(self) -> None:
        super().__init__()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._poll)
        self._last: tuple[int, int] | None = None
        self._ticks = 0

    def _layout(self) -> Layout:
        return Layout.from_qt()

    def start(self) -> None:
        self.layoutChanged.emit(self._layout())
        self._poll()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _poll(self) -> None:
        pos = QCursor.pos()
        point = (pos.x(), pos.y())
        if point != self._last:
            self._last = point
            self.moved.emit(float(point[0]), float(point[1]))
        self._ticks += 1
        if self._ticks % 120 == 0:
            self.layoutChanged.emit(self._layout())
