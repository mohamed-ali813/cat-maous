"""Pick the right renderer for every skin.

Smooth skins are drawn with soft vector paths (``smooth.CatPainter``); skins
whose ``style`` is ``pixel`` / ``pixel-hd`` / ``pixel-noir`` use the crisp
pixel-art grid (``pixel_art.CatPainter``).  Both expose the same tiny API, so
the overlay and the settings preview never need to know which one is active.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QPainter

from . import pixel_art, smooth

PIXEL_STYLES = ("pixel", "pixel-hd", "pixel-noir")
SMOOTH_STYLES = ("smooth", "vector", "soft")


def is_pixel_skin(skin: dict) -> bool:
    """True when this skin asks for the pixel-art renderer."""
    return str(skin.get("style") or "smooth").strip().lower() in PIXEL_STYLES


class CatPainter:
    """Factory returning a smooth or pixel painter for the given skin."""

    def __new__(cls, skin: dict, show_shadow: bool = True):
        impl = pixel_art.CatPainter if is_pixel_skin(skin) else smooth.CatPainter
        return impl(skin, show_shadow)


def draw_yarn_ball(
    painter: QPainter,
    center: QPointF,
    radius: float,
    spin: float,
    pixel: bool = False,
) -> None:
    """Draw the wool ball in the same style as the active cat."""
    if pixel:
        pixel_art.draw_yarn_ball(painter, center, radius, spin)
    else:
        smooth.draw_yarn_ball(painter, center, radius, spin)
