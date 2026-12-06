"""Cursor tracking on a classic X11 session (a thin alias of the Qt backend)."""

from __future__ import annotations

from .qt import QtCursorBackend


class X11CursorBackend(QtCursorBackend):
    name = "x11"
