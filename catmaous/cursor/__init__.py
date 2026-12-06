"""Cursor sources for Cat Maous."""

from .base import CursorBackend, create_backend, session_is_wayland

__all__ = ["CursorBackend", "create_backend", "session_is_wayland"]
