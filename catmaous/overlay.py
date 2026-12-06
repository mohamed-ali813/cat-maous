"""The transparent, click-through window the cat lives in.

On Wayland every native fullscreen window ends up on the active output, so the
overlay runs through XWayland with one window covering the whole virtual
desktop.  KWin's screen layout is reported in logical pixels, which is exactly
the coordinate space of this window (XWayland's global scale cancels out), so
the motion brain and the painter can share coordinates directly.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget

from .config import Config
from .layout import Layout
from .motion import Pose, YarnBall
from .painter import CatPainter, draw_yarn_ball

log = logging.getLogger(__name__)

IS_X11 = sys.platform.startswith("linux")


def _xprop(args: list[str]) -> None:
    if not IS_X11:
        return
    binary = shutil.which("xprop")
    if not binary:
        return
    try:
        subprocess.run(
            [binary, *args],
            capture_output=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("xprop failed: %s", exc)


class OverlayWindow(QWidget):
    def __init__(self, layout: Layout) -> None:
        super().__init__(None)
        self.setWindowTitle("Cat Maous")
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if IS_X11:
            # One XWayland window over the whole virtual desktop; the window
            # manager must not resize or decorate it.
            flags |= Qt.WindowType.BypassWindowManagerHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._layout = layout
        self._anchor = QPointF(layout.virtual.center())
        self._pose = Pose()
        self._config = Config()
        self._painter: CatPainter | None = None
        self._ball: YarnBall | None = None
        self._last_rect = QRect()
        self._shown_once = False
        self._last_signature: tuple | None = None
        self._last_anchor: QPointF | None = None
        self._skipped = 0
        self.setGeometry(layout.virtual)

    # ------------------------------------------------------------------ scene
    def set_layout(self, layout: Layout) -> None:
        if layout == self._layout:
            return
        self._layout = layout
        self.setGeometry(layout.virtual)
        self.update()

    def set_skin(self, skin: dict, show_shadow: bool) -> None:
        self._painter = CatPainter(skin, show_shadow)
        # The skin is not part of the frame signature, so the next frame has to
        # be painted even if the pose did not move.
        self._last_signature = None
        self._last_anchor = None
        self._skipped = 0
        self._last_rect = QRect()
        self.update()

    def set_scene(
        self,
        anchor: QPointF,
        pose: Pose,
        config: Config,
        ball: YarnBall | None = None,
    ) -> None:
        self._anchor = anchor
        self._pose = pose
        self._config = config
        self._ball = ball
        if not self.isVisible():
            return
        rect = self._scene_rect(anchor, pose, config)
        if ball is not None:
            rect = rect.united(self._ball_rect(ball))
        # Skip frames that would draw exactly the same pixels: at 48 px the cat
        # moves a fraction of a pixel per frame, and repainting a translucent
        # X11 window costs far more than the drawing itself.
        signature = self._visual_signature(pose, config, ball)
        moved = 0.0
        if self._last_anchor is not None:
            moved = abs(anchor.x() - self._last_anchor.x()) + abs(
                anchor.y() - self._last_anchor.y()
            )
        if signature == self._last_signature and moved < 0.5 and self._skipped < 1:
            self._skipped += 1
            return
        self._skipped = 0
        self._last_signature = signature
        self._last_anchor = QPointF(anchor)
        dirty = rect if self._last_rect.isNull() else rect.united(self._last_rect)
        self._last_rect = rect
        self.update(dirty)

    @staticmethod
    def _visual_signature(pose: Pose, config: Config, ball: YarnBall | None) -> tuple:
        """Everything that changes the picture, quantised to what is visible."""

        def q(value: float, step: float) -> int:
            return int(round(float(value) / step))

        parts = [
            config.size,
            round(float(config.opacity), 2),
            config.show_shadow,
            pose.facing,
            pose.state,
            pose.expr,
            q(pose.walk_phase, 0.12),
            q(pose.walk_amp, 0.05),
            q(pose.bob, 0.4),
            q(pose.lean, 0.4),
            q(pose.blink, 0.04),
            q(pose.look_x, 0.4),
            q(pose.look_y, 0.4),
            q(pose.sit, 0.05),
            q(pose.sleep, 0.05),
            q(pose.head_tilt, 0.4),
            q(pose.tail_phase, 0.12),
            q(pose.ear_twitch, 0.08),
            q(pose.yaw, 0.4),
            q(pose.meow, 0.05),
            q(pose.purr, 0.05),
            q(pose.startle, 0.05),
            q(pose.play, 0.06),
            q(pose.pounce, 0.05),
            q(pose.bat_phase, 0.2),
            q(pose.swat, 0.08),
            q(pose.turn, 0.1),
            q(pose.breathe, 0.02),
            q(pose.expr_amt, 0.08),
        ]
        if pose.sleep > 0.3:
            parts.append(int(pose.time * 5))  # the floating Zzz
        if ball is not None:
            parts.append(
                (q(ball.pos.x(), 0.5), q(ball.pos.y(), 0.5), q(ball.spin, 0.15))
            )
        return tuple(parts)

    def _ball_rect(self, ball: YarnBall) -> QRect:
        offset = self._layout.virtual.topLeft()
        radius = ball.radius * 1.4 + 8
        return QRect(
            int(ball.pos.x() - offset.x() - radius),
            int(ball.pos.y() - offset.y() - radius),
            int(radius * 2),
            int(radius * 2),
        ).intersected(self.rect())

    # ------------------------------------------------------------------ paint
    def _scene_rect(self, anchor: QPointF, pose: Pose, config: Config) -> QRect:
        """The area that has to be repainted for this frame.

        The painter knows its own ink bounds (a raised tail or a leaning body
        reaches further than the body alone), so the dirty rectangle follows
        that instead of a fixed guess.
        """
        scale = config.size * max(1.0, self._layout.compensation(anchor))
        if self._painter is not None:
            local = self._painter.bounds(scale)
            rect = QRectF(
                anchor.x() + local.left() - 4,
                anchor.y() + local.top() - 4,
                local.width() + 8,
                local.height() + 8,
            ).toAlignedRect()
        else:
            left = anchor.x() - scale * 0.85
            top = anchor.y() - scale * 1.55
            rect = QRectF(left, top, scale * 1.7, scale * 1.75).toAlignedRect()
        return rect.intersected(self.rect())

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._painter is None:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            if self._config.opacity < 0.999:
                painter.setOpacity(max(0.05, min(1.0, self._config.opacity)))
            offset = self._layout.virtual.topLeft()
            anchor = QPointF(self._anchor.x() - offset.x(), self._anchor.y() - offset.y())
            comp = max(1.0, self._layout.compensation(self._anchor))
            size = self._config.size * comp
            if self._ball is not None:
                ball_offset = self._layout.virtual.topLeft()
                draw_yarn_ball(
                    painter,
                    QPointF(
                        self._ball.pos.x() - ball_offset.x(),
                        self._ball.pos.y() - ball_offset.y(),
                    ),
                    max(4.0, self._ball.radius),
                    self._ball.spin,
                    pixel=getattr(self._painter, "is_pixel", False),
                )
            self._painter.draw(
                painter,
                anchor,
                size,
                self._pose,
            )
        finally:
            painter.end()

    # ------------------------------------------------------------------- show
    def show_overlay(self) -> None:
        # Creating the native window before ``show`` lets us set the X11
        # window type first; KWin then leaves the window out of the liquid-glass
        # blur effect (a "notification" is never blurred).
        wid = int(self.winId())
        self._set_x11_hints(wid)
        self.show()
        if not self._shown_once:
            self._shown_once = True
            QTimer.singleShot(0, lambda: self._set_x11_hints(wid))
            QTimer.singleShot(350, lambda: self._set_x11_hints(wid))

    def _set_x11_hints(self, wid: int) -> None:
        if not IS_X11:
            return
        window = hex(wid)
        _xprop(
            [
                "-id",
                window,
                "-f",
                "_NET_WM_WINDOW_TYPE",
                "32a",
                "-set",
                "_NET_WM_WINDOW_TYPE",
                "_NET_WM_WINDOW_TYPE_NOTIFICATION",
            ]
        )
        _xprop(
            [
                "-id",
                window,
                "-f",
                "_KDE_NET_WM_BLUR_BEHIND_REGION",
                "32c",
                "-set",
                "_KDE_NET_WM_BLUR_BEHIND_REGION",
                "0, 0, 0, 0",
            ]
        )

    def toggle(self) -> bool:
        if self.isVisible():
            self.hide()
            return False
        self.show_overlay()
        if self._painter is not None:
            self.update()
        return True

    def raise_safely(self) -> None:
        if self.isVisible() and self._config.always_on_top:
            self.raise_()
