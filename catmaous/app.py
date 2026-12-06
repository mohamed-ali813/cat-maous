"""Cat Maous – a cute chibi cat that lives on the KDE desktop.

Run ``python3 -m catmaous`` or the ``cat-maous`` wrapper installed by
``install.sh``.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import math
import os
import signal
import sys
import time
import traceback
from pathlib import Path

from PyQt6.QtCore import QFileSystemWatcher, QObject, QPointF, QRect, QTimer, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication

from . import __version__
from .config import (
    APP_ID,
    BUNDLED_SKINS_DIR,
    CONFIG_PATH,
    LOG_PATH,
    USER_SKINS_DIR,
    Config,
    config_mtime,
    load_config,
    save_config,
)
from .cursor import create_backend, session_is_wayland
from .layout import Layout
from .mischief import close_active_window, open_random_app
from .motion import CatBrain
from .overlay import OverlayWindow
from .settings import SettingsDialog, make_app_icon
from .skins import ensure_user_skins_dir, load_skins
from .touch import TouchWindow
from .tray import TrayIcon

log = logging.getLogger("catmaous")


def _instance_suffix() -> str:
    """A per-user tag for the local socket (``os.getuid`` is POSIX only)."""
    if hasattr(os, "getuid"):
        return str(os.getuid())
    name = os.environ.get("USERNAME") or os.environ.get("USER") or "user"
    return "".join(char for char in name if char.isalnum()) or "user"

SERVER_NAME = f"cat-maous-{_instance_suffix()}"


# --------------------------------------------------------------------- helpers
def prepare_environment() -> None:
    """Force XWayland when running on Wayland (native fullscreen is unusable)."""
    if not session_is_wayland():
        return
    if os.environ.get("CAT_MAOUS_ALLOW_WAYLAND") == "1":
        return
    current = os.environ.get("QT_QPA_PLATFORM", "")
    if current in {"offscreen", "minimal", "vnc"}:
        return
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    if not os.environ.get("DISPLAY"):
        log.warning("no DISPLAY found; the overlay needs XWayland to be running")


def setup_logging(debug: bool) -> None:
    handlers: list[logging.Handler] = []
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            logging.handlers.RotatingFileHandler(
                LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8"
            )
        )
    except OSError:
        pass
    if debug or sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers or [logging.NullHandler()],
    )


def _send_to_running_instance(command: str, timeout: int = 500) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(timeout):
        return False
    socket.write(command.encode("utf-8") + b"\n")
    socket.waitForBytesWritten(timeout)
    socket.disconnectFromServer()
    return True


class SingleInstance(QObject):
    command = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._accept)
        QLocalServer.removeServer(SERVER_NAME)
        if not self._server.listen(SERVER_NAME):
            log.warning("could not listen for other instances: %s", self._server.errorString())

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            connection = self._server.nextPendingConnection()
            if connection is None:
                continue
            connection.waitForReadyRead(300)
            data = bytes(connection.readAll()).decode("utf-8", "replace").strip()
            connection.disconnectFromServer()
            connection.deleteLater()
            if data:
                log.info("command received: %r", data)
                self.command.emit(data)

    def close(self) -> None:
        self._server.close()
        QLocalServer.removeServer(SERVER_NAME)


class CatMaous(QObject):
    def __init__(self, app: QApplication, config: Config, config_path: Path) -> None:
        super().__init__()
        self.app = app
        self.config = config
        self.config_path = config_path
        self._config_mtime = config_mtime(config_path)
        self.skins = load_skins()
        ensure_user_skins_dir()

        # A JSON dropped into the skins folder shows up without a restart.
        self._skins_watcher = QFileSystemWatcher(self)
        self._skins_watcher.directoryChanged.connect(self._queue_skins_reload)
        self._skins_watcher.fileChanged.connect(self._queue_skins_reload)
        self._skins_reload_timer = QTimer(self)
        self._skins_reload_timer.setSingleShot(True)
        self._skins_reload_timer.setInterval(350)
        self._skins_reload_timer.timeout.connect(self.reload_skins)
        self._watch_skin_dirs()

        self.layout = Layout.from_kscreen() or Layout.from_qt()
        log.info(
            "layout: virtual=%sx%s screens=%s",
            self.layout.virtual.width(),
            self.layout.virtual.height(),
            ", ".join(f"{s.name}:{s.rect.width()}x{s.rect.height()}@{s.dpr}" for s in self.layout.screens),
        )

        self.brain = CatBrain(self.layout, self.config)
        self.overlay = OverlayWindow(self.layout)
        self.overlay.set_skin(self._skin(), self.config.show_shadow)

        # A transparent patch that follows the cat so it can be clicked.
        self.touch = TouchWindow()
        self.touch.pressed.connect(self._on_cat_pressed)
        self.touch.doubleClicked.connect(self.give_ball)

        self.tray: TrayIcon | None = None
        if TrayIcon.available() and not app.property("catmaousNoTray"):
            self.tray = TrayIcon(self.config, self.skins)
            self.tray.settingsRequested.connect(self.open_settings)
            self.tray.quitRequested.connect(self.quit)
            self.tray.skinSelected.connect(self.set_skin)
            self.tray.modeSelected.connect(self.set_mode)
            self.tray.visibleChanged.connect(self.set_visible)
            self.tray.reloadRequested.connect(self.reload_skins)
            self.tray.toyRequested.connect(self.toggle_ball)

        self.settings_dialog: SettingsDialog | None = None
        self._cursor_backend = None
        self._cursor_pos: QPointF | None = None
        self._last_tick = time.monotonic()
        self._raised = 0.0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._apply_fps()

        self.overlay.show_overlay()
        self._start_cursor_backend()

        if self.tray is not None:
            self.tray.show()
            self.tray.set_visible_state(True)

        self.timer.start()
        log.info("Cat Maous %s started (skin=%s mode=%s)", __version__, self.config.skin, self.config.mode)

    # ------------------------------------------------------------------ skins
    def _skin(self) -> dict:
        return self.skins.get(self.config.skin) or next(iter(self.skins.values()))

    # ------------------------------------------------------------------ cursor
    def _start_cursor_backend(self) -> None:
        if self._cursor_backend is not None:
            self._cursor_backend.stop()
            self._cursor_backend.deleteLater()
            self._cursor_backend = None
        backend = create_backend(self.config.mouse)
        backend.moved.connect(self._on_cursor)
        backend.layoutChanged.connect(self._on_layout)
        backend.failed.connect(self._on_backend_failed)
        try:
            backend.start()
        except Exception as exc:  # noqa: BLE001 - keep the cat alive
            log.exception("cursor backend failed to start")
            self._on_backend_failed(str(exc))
            return
        self._cursor_backend = backend
        log.info("cursor backend: %s", backend.name)

    def _on_cursor(self, x: float, y: float) -> None:
        self._cursor_pos = QPointF(x, y)

    def _on_layout(self, layout: Layout) -> None:
        if layout == self.layout:
            return
        log.info(
            "new layout: virtual=%sx%s (%s screens)",
            layout.virtual.width(),
            layout.virtual.height(),
            len(layout.screens),
        )
        self.layout = layout
        self.brain.set_layout(layout)
        self.overlay.set_layout(layout)

    def _on_backend_failed(self, message: str) -> None:
        log.warning("cursor tracking problem: %s", message)
        if self.tray is not None:
            self.tray.message("قط ماوس", "تعذّر تتبّع المؤشر، لكن القط سيستمر في التجوّل.")

    # ------------------------------------------------------------------- ticking
    def _apply_fps(self) -> None:
        # 60 fps is as smooth as this needs to be; more only costs CPU.
        fps = min(60, max(20, int(self.config.fps)))
        interval = max(16, int(round(1000 / fps)))
        self._base_interval = interval
        self.timer.setInterval(interval)

    def _pace(self, moving: bool) -> None:
        """Draw at the configured rate while moving, and at ~30 fps at rest.

        A sitting cat only sways its tail and blinks; repainting a still cat at
        120 fps would burn CPU for nothing.
        """
        if moving:
            interval = self._base_interval
        elif self.brain.state == "sleep":
            interval = 50          # a sleeping cat only needs a slow breath
        else:
            interval = max(self._base_interval, 33)
        if interval != self.timer.interval():
            self.timer.setInterval(interval)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.12, max(0.0, now - self._last_tick))
        self._last_tick = now
        if not self.overlay.isVisible():
            return
        self.brain.update(dt, now, self._cursor_pos, self.layout, self.config)
        self._run_effects()
        self.overlay.set_scene(self.brain.pos, self.brain.pose, self.config, self.brain.ball)
        self._follow_touch()
        velocity = math.hypot(self.brain.vel.x(), self.brain.vel.y())
        self._pace(self.brain.state in {"walk", "run"} or velocity > 6.0)
        if now - self._raised > 12.0:
            self._raised = now
            self.overlay.raise_safely()

    # ------------------------------------------------------------------ touch
    def _on_cat_pressed(self) -> None:
        self.brain.press(time.monotonic())

    def _follow_touch(self) -> None:
        """Keep the clickable patch on the cat without jittering."""
        if not self.overlay.isVisible():
            self.touch.hide_touch()
            return
        self.touch.show_touch()
        comp = max(1.0, self.layout.compensation(self.brain.pos))
        size = self.config.size * comp
        width = size * 0.86
        height = size * 1.02
        top_left = self.layout.virtual.topLeft()
        rect = QRect(
            int(self.brain.pos.x() - top_left.x() - width / 2),
            int(self.brain.pos.y() - top_left.y() - height),
            int(width),
            int(height),
        )
        self.touch.follow(rect)

    def give_ball(self) -> None:
        self.brain.toss_ball(time.monotonic())

    def toggle_ball(self) -> None:
        if self.brain.ball is None:
            self.give_ball()
        else:
            self.brain.take_ball()

    # ------------------------------------------------------------------ effects
    def _run_effects(self) -> None:
        """Carry out the one-shot things the cat decided to do."""
        for effect in self.brain.take_effects():
            if effect in {"meow", "meow_loud", "purr", "startle"}:
                # No sound pack is bundled any more; the effect still reaches
                # here, so recorded files can be hooked up in one place later.
                continue
            if effect == "close_window":
                log.info("mischief: closing the active window")
                close_active_window()
            elif effect == "open_app":
                opened = open_random_app()
                if opened:
                    log.info("mischief: opened %s", opened)

    # ------------------------------------------------------------------ settings
    def open_settings(self) -> None:
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self.config, self.skins)
            self.settings_dialog.saved.connect(self.apply_config)
        elif not self.settings_dialog.isVisible():
            # Reopening picks the current config up again; an already open
            # dialog keeps whatever the user has not saved yet.
            self.settings_dialog.refresh(self.config, self.skins)
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def apply_config(self, config: Config) -> None:
        old_mouse = self.config.mouse
        old_skin = self.config.skin
        self.config = config
        if config.skin not in self.skins:
            config.skin = next(iter(self.skins), "miso")
            self.config = config
        self.brain.cfg = config
        self.overlay.set_skin(self._skin(), config.show_shadow)
        self._apply_fps()
        if old_mouse != config.mouse:
            self._start_cursor_backend()
        if self.tray is not None:
            self.tray.refresh(config, self.skins)
        if old_skin != config.skin:
            log.info("skin changed to %s", config.skin)
        log.info("settings applied: skin=%s mode=%s size=%s", config.skin, config.mode, config.size)

    # -------------------------------------------------------------------- tray
    def set_skin(self, skin_id: str) -> None:
        if skin_id not in self.skins:
            return
        self.config.skin = skin_id
        self.config = self._normalised(self.config)
        save_config(self.config, self.config_path)
        self.overlay.set_skin(self._skin(), self.config.show_shadow)
        if self.tray is not None:
            self.tray.refresh(self.config, self.skins)

    def set_mode(self, mode: str) -> None:
        if mode not in {"mix", "follow", "wander"}:
            return
        self.config.mode = mode
        self.config = self._normalised(self.config)
        save_config(self.config, self.config_path)
        self.brain.cfg = self.config
        if self.tray is not None:
            self.tray.refresh(self.config, self.skins)

    @staticmethod
    def _normalised(config: Config) -> Config:
        from dataclasses import asdict

        from .config import normalise

        return normalise(asdict(config))

    def set_visible(self, visible: bool) -> None:
        if visible:
            self.overlay.show_overlay()
            self.overlay.update()
        else:
            self.overlay.hide()
            self.touch.hide_touch()
        if self.tray is not None:
            self.tray.set_visible_state(visible)

    def toggle_visible(self) -> None:
        self.set_visible(not self.overlay.isVisible())

    def reload_skins(self) -> None:
        known = set(self.skins)
        self.skins = load_skins()
        self._watch_skin_dirs()
        added = sorted(set(self.skins) - known)
        if added:
            log.info("new skins loaded: %s", ", ".join(added))
        if self.config.skin not in self.skins:
            self.config.skin = next(iter(self.skins), "miso")
        self.overlay.set_skin(self._skin(), self.config.show_shadow)
        if self.tray is not None:
            self.tray.refresh(self.config, self.skins)
        if self.settings_dialog is not None:
            self.settings_dialog.set_skins(self.skins)

    # ------------------------------------------------------------------ skins
    def _watch_skin_dirs(self) -> None:
        """(Re)arm the file watcher on both skin folders and their JSON files."""
        directories = [str(BUNDLED_SKINS_DIR), str(USER_SKINS_DIR)]
        watched = set(self._skins_watcher.directories())
        for directory in directories:
            if directory not in watched and Path(directory).is_dir():
                self._skins_watcher.addPath(directory)
        files = set(self._skins_watcher.files())
        for directory in (BUNDLED_SKINS_DIR, USER_SKINS_DIR):
            if not Path(directory).is_dir():
                continue
            for path in Path(directory).glob("*.json"):
                if str(path) not in files:
                    self._skins_watcher.addPath(str(path))

    def _queue_skins_reload(self, _path: str = "") -> None:
        self._skins_reload_timer.start()

    # -------------------------------------------------------------------- quit
    def quit(self) -> None:
        log.info("shutting down")
        self.timer.stop()
        if self.settings_dialog is not None:
            self.settings_dialog.close()
        if self._cursor_backend is not None:
            try:
                self._cursor_backend.stop()
            except Exception:  # noqa: BLE001
                log.exception("cursor backend stop failed")
            self._cursor_backend.deleteLater()
            self._cursor_backend = None
        if self.tray is not None:
            self.tray.hide()
        self.touch.hide_touch()
        self.touch.deleteLater()
        self.overlay.hide()
        self.overlay.deleteLater()
        self.app.quit()


# ------------------------------------------------------------------------ main
def _handle_command(app: CatMaous, command: str) -> None:
    command = command.splitlines()[0].strip().lower()
    log.info("handling command: %r", command)
    if command in {"settings", "show", "open"}:
        app.open_settings()
    elif command == "toggle":
        app.toggle_visible()
    elif command == "reload":
        app.reload_skins()
    elif command == "quit":
        app.quit()


def _install_signal_handlers(app: CatMaous) -> None:
    def handler(_signum, _frame):
        QTimer.singleShot(0, app.quit)

    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):
        signals.append(signal.SIGHUP)
    for sig in signals:
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            pass
    # Give Python a chance to run signal handlers while Qt owns the loop.
    pump = QTimer(app)
    pump.timeout.connect(lambda: None)
    pump.start(200)
    app._signal_pump = pump  # type: ignore[attr-defined]


def _install_excepthook(app: CatMaous) -> None:
    def hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log.critical("unhandled exception:\n%s", text)
        try:
            app.quit()
        finally:
            sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    parser = argparse.ArgumentParser(prog="cat-maous", description="قطة كيوت تعيش على سطح المكتب")
    parser.add_argument("--settings", action="store_true", help="افتح الإعدادات بعد البدء")
    parser.add_argument("--quit", action="store_true", help="أغلق النسخة التي تعمل")
    parser.add_argument("--toggle", action="store_true", help="أظهر/أخفِ القطة")
    parser.add_argument("--no-tray", action="store_true", help="بدون أيقونة في صينية النظام")
    parser.add_argument("--reset", action="store_true", help="استعد الإعدادات الافتراضية")
    parser.add_argument("--layout", action="store_true", help="اطبع تخطيط الشاشات ثم اخرج")
    parser.add_argument("--debug", action="store_true", help="سجّل تفاصيل أكثر")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv[1:])

    if args.layout:
        prepare_environment()
        app = QApplication(argv)
        layout = Layout.from_kscreen() or Layout.from_qt()
        print("virtual:", layout.virtual.getRect())
        for screen in layout.screens:
            print(f"  {screen.name}: {screen.rect.getRect()} dpr={screen.dpr}")
        app.quit()
        return 0

    if args.reset:
        try:
            if CONFIG_PATH.exists():
                backup = CONFIG_PATH.with_suffix(".json.bak")
                CONFIG_PATH.replace(backup)
                print(f"تم حفظ النسخة القديمة في {backup}")
        except OSError as exc:
            print(f"تعذّر إعادة الضبط: {exc}")

    if args.quit or args.toggle:
        command = "quit" if args.quit else "toggle"
        if _send_to_running_instance(command):
            print("تم إرسال الأمر إلى النسخة العاملة.")
            return 0
        if args.quit:
            print("لا توجد نسخة عاملة.")
            return 1

    prepare_environment()
    setup_logging(args.debug)

    app = QApplication(argv)
    app.setQuitOnLastWindowClosed(False)

    # A second launch simply asks the running cat for its settings window.
    if _send_to_running_instance("settings"):
        log.info("another instance is running; asked it to show settings")
        return 0

    app.setApplicationName("Cat Maous")
    app.setApplicationDisplayName("قط ماوس")
    app.setOrganizationName("Cat Maous")
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(make_app_icon())
    app.setProperty("catmaousNoTray", args.no_tray)

    config, config_path = load_config()
    if config.skin not in load_skins():
        log.warning("configured skin %r was not found; falling back", config.skin)
        config.skin = "miso"
        save_config(config, config_path)

    single = SingleInstance()
    cat = CatMaous(app, config, config_path)
    single.command.connect(lambda command: _handle_command(cat, command))
    _install_signal_handlers(cat)
    _install_excepthook(cat)

    if args.settings:
        QTimer.singleShot(250, cat.open_settings)

    # Free the single-instance socket on clean and not-so-clean exits.
    app.aboutToQuit.connect(single.close)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
