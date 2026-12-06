"""Cursor tracking backends.

The cat needs to know where the mouse is.  Depending on the session there are
three ways to find out:

* ``kwin`` – a tiny persistent KWin script polls ``workspace.cursorPos`` and
  pushes the position to us over D-Bus.  This is the only reliable way on
  Wayland (Linux only).
* ``qt`` / ``x11`` – simply read ``QCursor.pos()`` (classic X11 sessions and
  every other platform, including Windows).
* ``off`` – no tracking at all; the cat just wanders.

Every backend also reports the screen layout, so the motion brain and the
overlay always agree on where the screens are.  The Linux-only modules import
``PyQt6.QtDBus``, which does not exist on Windows, so they are imported lazily.
"""

from __future__ import annotations

import os
import sys

from PyQt6.QtCore import QObject, pyqtSignal


class CursorBackend(QObject):
    """Common interface for all cursor sources."""

    moved = pyqtSignal(float, float)
    layoutChanged = pyqtSignal(object)  # catmaous.layout.Layout
    failed = pyqtSignal(str)

    name = "none"

    def start(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def stop(self) -> None:  # pragma: no cover - interface
        pass


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def session_is_wayland() -> bool:
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return True
    return bool(os.environ.get("WAYLAND_DISPLAY")) or bool(os.environ.get("KWIN_WAYLAND"))


def create_backend(choice: str) -> CursorBackend:
    """Build the requested backend, falling back to something sensible."""
    choice = (choice or "auto").strip().lower()
    if choice == "off":
        from .none import NullCursorBackend

        return NullCursorBackend()

    if not is_linux():
        from .qt import QtCursorBackend

        return QtCursorBackend()

    from .x11 import X11CursorBackend

    if choice == "x11":
        return X11CursorBackend()
    if choice == "kwin":
        from .kwin import KWinCursorBackend

        return KWinCursorBackend()
    # auto
    if session_is_wayland():
        from .kwin import KWinCursorBackend

        return KWinCursorBackend()
    return X11CursorBackend()
