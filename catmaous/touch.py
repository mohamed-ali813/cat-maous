"""The little clickable patch that follows the cat.

The overlay window itself is click-through, which is what makes the cat feel
like part of the desktop.  To be able to *touch* it, a second, tiny, completely
transparent window sits exactly on the cat and accepts clicks.  It never takes
focus, never appears in the task bar and is moved with the cat.
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from .overlay import _xprop

log = logging.getLogger(__name__)


class TouchWindow(QWidget):
    pressed = pyqtSignal()
    doubleClicked = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("Cat Maous touch")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._last = QRect()
        self._hinted = False

    # ------------------------------------------------------------------ follow
    def follow(self, rect: QRect) -> None:
        """Sit exactly on the cat; ignored unless it actually moved."""
        if rect == self._last:
            return
        if abs(rect.x() - self._last.x()) < 2 and abs(rect.y() - self._last.y()) < 2:
            return
        self._last = rect
        self.setGeometry(rect)

    # ------------------------------------------------------------------ events
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def show_touch(self) -> None:
        if not self._hinted:
            # A window type KWin does not decorate: no shadow, no blur, and no
            # dark rectangle showing through behind the cat.
            self._hinted = True
            wid = int(self.winId())
            self._set_x11_hints(wid)
        if not self.isVisible():
            self.show()
            self.update()

    def _set_x11_hints(self, wid: int) -> None:
        window = hex(wid)
        _xprop([
            "-id", window,
            "-f", "_NET_WM_WINDOW_TYPE", "32a",
            "-set", "_NET_WM_WINDOW_TYPE", "_NET_WM_WINDOW_TYPE_NOTIFICATION",
        ])
        _xprop([
            "-id", window,
            "-f", "_KDE_NET_WM_BLUR_BEHIND_REGION", "32c",
            "-set", "_KDE_NET_WM_BLUR_BEHIND_REGION", "0, 0, 0, 0",
        ])

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        # Clear the whole patch to transparent: without this some compositors
        # show the uninitialised surface as a dark plate behind the cat.
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))
        painter.end()

    def hide_touch(self) -> None:
        if self.isVisible():
            self.hide()
