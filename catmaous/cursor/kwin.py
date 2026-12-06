"""Track the mouse on Wayland with the help of a small KWin script.

KWin scripts can read ``workspace.cursorPos`` but cannot talk to Python
directly.  The trick documented by the KWin community (and verified on Plasma
6.8) is:

1. register a D-Bus service in this process,
2. load a persistent KWin script that polls the cursor with a ``QTimer`` and
   calls our D-Bus method,
3. unload the script again when the cat goes away.

Qt's ``QDBusAbstractAdaptor`` needs the interface information both as a class
attribute (``Q_CLASSINFO`` equivalent) and as introspection XML.  The PyQt
syntax for that is the ``@pyqtClassInfo`` decorator on the adaptor class.
"""

from __future__ import annotations

import json
import logging

from PyQt6.QtCore import QObject, QTimer, pyqtClassInfo, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusAbstractAdaptor, QDBusConnection, QDBusInterface

from ..config import STATE_HOME
from ..layout import Layout
from .base import CursorBackend

log = logging.getLogger(__name__)

SERVICE = "org.catmaous.Cursor"
PATH = "/Cursor"
INTERFACE = "org.catmaous.Cursor"
PLUGIN_NAME = "catmaous-cursor-tracker"

INTROSPECTION = f"""<interface name="{INTERFACE}">
  <method name="update">
    <arg type="i" direction="in"/>
    <arg type="i" direction="in"/>
  </method>
  <method name="layout">
    <arg type="s" direction="in"/>
  </method>
</interface>"""


@pyqtClassInfo("D-Bus Interface", INTERFACE)
@pyqtClassInfo("D-Bus Introspection", INTROSPECTION)
class _CursorAdaptor(QDBusAbstractAdaptor):
    cursor = pyqtSignal(int, int)
    layoutText = pyqtSignal(str)

    @pyqtSlot(int, int)
    def update(self, x: int, y: int) -> None:  # noqa: D401 - D-Bus callback
        self.cursor.emit(int(x), int(y))

    @pyqtSlot(str)
    def layout(self, payload: str) -> None:  # noqa: D401 - D-Bus callback
        self.layoutText.emit(payload)


KWIN_SCRIPT_TEMPLATE = """// Cat Maous cursor tracker (generated automatically; do not edit).
var catmaousPushLayout = function () {
    var v = workspace.virtualScreenGeometry;
    var screens = workspace.screens;
    var parts = [];
    for (var i = 0; i < screens.length; i++) {
        var s = screens[i];
        var g = s.geometry;
        parts.push('{"name":"' + s.name + '","x":' + g.x + ',"y":' + g.y +
                   ',"w":' + g.width + ',"h":' + g.height +
                   ',"dpr":' + s.devicePixelRatio + '}');
    }
    var payload = '{"virtual":{"x":' + v.x + ',"y":' + v.y + ',"w":' + v.width +
                  ',"h":' + v.height + '},"screens":[' + parts.join(",") + ']}';
    callDBus("%(service)s", "%(path)s", "%(interface)s", "layout", payload);
};

var catmaousCursorTimer = new QTimer();
catmaousCursorTimer.interval = 100;
catmaousCursorTimer.timeout.connect(function () {
    var p = workspace.cursorPos;
    callDBus("%(service)s", "%(path)s", "%(interface)s", "update", p.x, p.y);
});
catmaousCursorTimer.start();

catmaousPushLayout();
var catmaousLayoutTimer = new QTimer();
catmaousLayoutTimer.interval = 4000;
catmaousLayoutTimer.timeout.connect(catmaousPushLayout);
catmaousLayoutTimer.start();
"""


class KWinCursorBackend(CursorBackend):
    name = "kwin"

    def __init__(self) -> None:
        super().__init__()
        self._bus = QDBusConnection.sessionBus()
        self._adaptor: _CursorAdaptor | None = None
        self._object = QObject()
        self._registered = False
        self._script_path = STATE_HOME / "cat-maous" / "cursor-tracker.js"
        self._loaded_path: str | None = None
        self._script_id: int | None = None
        self._running_index: int | None = None
        self._last: tuple[int, int] | None = None

    # ------------------------------------------------------------------ start
    def start(self) -> None:
        self._adaptor = _CursorAdaptor(self._object)
        self._adaptor.cursor.connect(self._on_cursor)
        self._adaptor.layoutText.connect(self._on_layout)

        if not self._bus.registerObject(PATH, self._object):
            log.warning("could not register D-Bus object %s: %s", PATH, self._bus.lastError().message())
        if not self._bus.registerService(SERVICE):
            message = self._bus.lastError().message()
            log.warning("could not own D-Bus service %s: %s", SERVICE, message)
            self.failed.emit(f"تعذّر تسجيل خدمة D-Bus: {message}")
        self._registered = True

        if not self._write_script():
            return
        self._run_script()

    def _write_script(self) -> bool:
        try:
            self._script_path.parent.mkdir(parents=True, exist_ok=True)
            payload = KWIN_SCRIPT_TEMPLATE % {
                "service": SERVICE,
                "path": PATH,
                "interface": INTERFACE,
            }
            self._script_path.write_text(payload, encoding="utf-8")
            return True
        except OSError as exc:
            log.error("could not write KWin script: %s", exc)
            self.failed.emit(f"تعذّر كتابة سكربت كِوين: {exc}")
            return False

    def _run_script(self) -> None:
        if not self._bus.isConnected():
            self.failed.emit("جلسة D-Bus غير متاحة")
            return
        scripting = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
        if not scripting.isValid():
            log.warning("KWin scripting interface is not available")
            self.failed.emit("واجهة سكربتات كِوين غير متاحة (هل يعمل كِوين؟)")
            return

        # Make sure an earlier copy (for example after a crash) is gone.
        scripting.call("unloadScript", PLUGIN_NAME)
        scripting.call("unloadScript", str(self._script_path))

        reply = scripting.call("loadScript", str(self._script_path), PLUGIN_NAME)
        arguments = reply.arguments() if reply is not None else []
        if not arguments:
            log.warning(
                "loadScript failed: %s",
                reply.errorMessage() if reply is not None else "no reply",
            )
            self.failed.emit("تعذّر تحميل سكربت تتبّع المؤشر في كِوين")
            return
        try:
            script_id = int(arguments[0])
        except (TypeError, ValueError):
            log.warning("loadScript returned an unexpected value: %r", arguments)
            return

        self._script_id = script_id
        self._loaded_path = str(self._script_path)
        # KWin reads the file asynchronously; calling run() in the same event
        # loop turn would execute an empty script.  A short delay makes the
        # tracker start reliably.
        QTimer.singleShot(250, self._run_loaded_script)

    def _run_loaded_script(self) -> None:
        script_id = getattr(self, "_script_id", None)
        if script_id is None or self._loaded_path is None:
            return
        # "loadScript" returns the index that is exposed as
        # /Scripting/Script<index>, but indices left over from earlier runs can
        # shift it.  Probe the returned index first and only then its
        # neighbours; running the wrong object silently leaves the tracker
        # asleep, which is exactly how cursor following used to break.
        for index in (script_id, script_id - 1, script_id + 1):
            if index < 0:
                continue
            script = QDBusInterface(
                "org.kde.KWin",
                f"/Scripting/Script{index}",
                "org.kde.kwin.Script",
                self._bus,
            )
            if not script.isValid():
                continue
            script.call("run")
            self._running_index = index
            log.info(
                "KWin cursor tracker loaded (script id %s at /Scripting/Script%s)",
                script_id,
                index,
            )
            return
        log.warning("no valid KWin script object for id %s", script_id)
        self.failed.emit("تعذّر تشغيل سكربت تتبّع المؤشر في كِوين")

    # ------------------------------------------------------------------- stop
    def stop(self) -> None:
        if self._loaded_path:
            scripting = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
            if scripting.isValid():
                scripting.call("unloadScript", PLUGIN_NAME)
                scripting.call("unloadScript", self._loaded_path)
            self._loaded_path = None
            self._script_id = None
            self._running_index = None
        if self._registered:
            try:
                self._bus.unregisterObject(PATH)
            except Exception:  # noqa: BLE001 - never let shutdown crash
                pass
            self._registered = False

    # ---------------------------------------------------------------- signals
    def _on_cursor(self, x: int, y: int) -> None:
        point = (int(x), int(y))
        if point == self._last:
            return
        if self._last is None:
            log.info("cursor updates are flowing: %s, %s", x, y)
        self._last = point
        self.moved.emit(float(x), float(y))

    def _on_layout(self, payload: str) -> None:
        if not getattr(self, "_got_layout", False):
            self._got_layout = True
            log.info("KWin layout report received")
        try:
            raw = json.loads(payload)
        except json.JSONDecodeError:
            log.warning("could not parse KWin layout: %r", payload)
            return
        layout = Layout.from_payload(raw)
        if layout is not None:
            self.layoutChanged.emit(layout)
        else:
            log.warning("invalid KWin layout payload: %r", payload)
