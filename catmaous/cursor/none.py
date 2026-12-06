"""No cursor tracking at all – the cat simply lives its own life."""

from __future__ import annotations

from PyQt6.QtCore import QTimer

from ..layout import Layout
from .base import CursorBackend


class NullCursorBackend(CursorBackend):
    name = "off"

    def __init__(self) -> None:
        super().__init__()
        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(lambda: self.layoutChanged.emit(Layout.from_qt()))

    def start(self) -> None:
        self.layoutChanged.emit(Layout.from_qt())
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
