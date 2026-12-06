"""The unexpected things a bored cat does.

Closing the window you are working in and opening a random application are
carried out here, outside the motion brain, so a failing desktop call can never
disturb the animation.

On Linux/Wayland closing uses a one-shot KWin script
(``workspace.activeWindow.close()``), the only reliable way to touch another
window there; opening picks a random installed ``.desktop`` entry and launches
it with GIO.  On Windows the same two actions use ``user32.PostMessageW`` and
the Start Menu shortcuts, so the cat's mischief works on every supported
platform.
"""

from __future__ import annotations

import configparser
import logging
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QTimer

from .config import STATE_HOME

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform.startswith("win")

DESKTOP_DIRS = (
    Path("/usr/share/applications"),
    Path("/usr/local/share/applications"),
    Path.home() / ".local/share/applications",
    Path.home() / ".local/share/flatpak/exports/share/applications",
    Path("/var/lib/flatpak/exports/share/applications"),
)

# Never launched by surprise: session plumbing and things that would be
# actively harmful to start on top of whatever the user is doing.
BLOCKED_HINTS = (
    "cat-maous",
    "catmaous",
    "installer",
    "softwarecenter",
    "gparted",
    "kwin",
    "plasma",
    "xorg",
    "nvidia",
    "systemd",
    "term",
    "konsole",
    "alacritty",
    "kitty",
    "wezterm",
    "yakuake",
    "cmd",
    "powershell",
    "regedit",
    "taskmgr",
    "control panel",
    "uninstall",
    "settings",
)

PREFERRED = (
    "firefox",
    "chromium",
    "google-chrome",
    "dolphin",
    "kate",
    "code",
    "gwenview",
    "spectacle",
    "kcalc",
    "filelight",
    "discover",
    "systemsettings",
    "krdc",
    "khelpcenter",
    "kmail",
    "korganizer",
    "okular",
    "gimp",
    "inkscape",
    "vlc",
    "haruna",
    "elisa",
    "kamoso",
    "kdeconnect",
    "notepad",
    "mspaint",
    "explorer",
    "calculator",
    "calc",
    "paint",
)

CLOSE_SCRIPT = """// Cat Maous mischief: close whatever the user is looking at.
var w = workspace.activeWindow;
if (w) {
    var cls = ('' + (w.resourceClass || '')).toLowerCase();
    var title = '' + (w.caption || '');
    if (cls.indexOf('catmaous') < 0 && cls.indexOf('cat-maous') < 0 && title.indexOf('قط') < 0) {
        w.close();
    }
}
"""

_live: list = []
_rng = random.Random()


# --------------------------------------------------------------------- closing
def close_active_window() -> bool:
    """Close the focused window.  False when the desktop cannot be reached."""
    if IS_WINDOWS:
        return _win_close_active_window()
    return _kwin_close_active_window()


def _win_close_active_window() -> bool:
    try:
        import ctypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        owner = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == os.getpid():
            log.info("mischief: the active window is our own, not closing it")
            return False
        # WM_CLOSE: the same request the title bar's X button sends, so the
        # application can still ask to save its work.
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    except Exception as exc:  # noqa: BLE001 - mischief must never crash the cat
        log.warning("mischief: could not close the active window: %s", exc)
        return False
    log.info("mischief: closing the active window")
    return True


def _scripting():
    from PyQt6.QtDBus import QDBusConnection, QDBusInterface

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None, None
    interface = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", bus)
    if not interface.isValid():
        return None, None
    return bus, interface


def _kwin_close_active_window() -> bool:
    """Ask KWin to close the focused window. False when KWin is unreachable."""
    from PyQt6.QtDBus import QDBusInterface

    bus, scripting = _scripting()
    if scripting is None:
        log.info("mischief: KWin scripting is unavailable, not closing anything")
        return False
    path = STATE_HOME / "cat-maous" / "mischief-close.js"
    name = "catmaous-mischief-close"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CLOSE_SCRIPT, encoding="utf-8")
    except OSError as exc:
        log.warning("mischief: could not write the close script: %s", exc)
        return False

    scripting.call("unloadScript", name)
    reply = scripting.call("loadScript", str(path), name)
    arguments = reply.arguments() if reply is not None else []
    if not arguments:
        log.info("mischief: KWin refused the close script")
        return False
    try:
        index = int(arguments[0])
    except (TypeError, ValueError):
        return False

    _live.append(scripting)

    def run() -> None:
        for candidate in (index, index - 1, index + 1):
            if candidate < 0:
                continue
            script = QDBusInterface(
                "org.kde.KWin",
                f"/Scripting/Script{candidate}",
                "org.kde.kwin.Script",
                bus,
            )
            if script.isValid():
                script.call("run")
                _live.append(script)
                log.info("mischief: closing the active window")
                break
        QTimer.singleShot(500, lambda: _unload(scripting, name, path))

    QTimer.singleShot(260, run)
    return True


def _unload(scripting, name: str, path: Path) -> None:
    try:
        scripting.call("unloadScript", name)
        scripting.call("unloadScript", str(path))
    except Exception:  # noqa: BLE001 - cleanup is best effort
        pass


# --------------------------------------------------------------------- opening
def open_random_app() -> str | None:
    """Launch a random installed application and return its name."""
    if IS_WINDOWS:
        return _win_open_random_app()
    return _linux_open_random_app()


def _candidates() -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()
    for directory in DESKTOP_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.desktop")):
            key = path.name.lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(path)
    return found


def _usable(path: Path) -> tuple[str, str] | None:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment] - keys are case sensitive
    try:
        parser.read(path, encoding="utf-8")
    except Exception:  # noqa: BLE001 - broken entries are simply skipped
        return None
    if not parser.has_section("Desktop Entry"):
        return None
    entry = parser["Desktop Entry"]
    if entry.get("Type", "Application") != "Application":
        return None
    for flag in ("NoDisplay", "Hidden"):
        if entry.get(flag, "false").strip().lower() == "true":
            return None
    if entry.get("Terminal", "false").strip().lower() == "true":
        return None
    command = entry.get("Exec", "").strip()
    if not command or not entry.get("Name"):
        return None
    haystack = f"{path.name} {command}".lower()
    if any(hint in haystack for hint in BLOCKED_HINTS):
        return None
    return entry.get("Name", path.stem), command


def _linux_open_random_app() -> str | None:
    options: list[tuple[str, Path]] = []
    for path in _candidates():
        entry = _usable(path)
        if entry is not None:
            options.append((entry[0], path))
    if not options:
        log.info("mischief: no launchable applications found")
        return None

    preferred = [
        item
        for item in options
        if any(hint in item[0].lower() or hint in item[1].name.lower() for hint in PREFERRED)
    ]
    pool = preferred if preferred and _rng.random() < 0.7 else options
    name, path = _rng.choice(pool)

    launcher = shutil.which("gio")
    if launcher:
        command = [launcher, "launch", str(path)]
    else:
        launcher = shutil.which("gtk-launch")
        if launcher is None:
            log.info("mischief: neither gio nor gtk-launch is installed")
            return None
        command = [launcher, path.name]

    try:
        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        log.warning("mischief: could not launch %s: %s", name, exc)
        return None
    log.info("mischief: opened %s", name)
    return name


def _win_start_menu_dirs() -> list[Path]:
    dirs: list[Path] = []
    for env in ("PROGRAMDATA", "APPDATA"):
        base = os.environ.get(env)
        if not base:
            continue
        dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def _win_open_random_app() -> str | None:
    options: list[Path] = []
    for directory in _win_start_menu_dirs():
        if not directory.is_dir():
            continue
        for path in directory.rglob("*.lnk"):
            lowered = f"{path.stem} {path}".lower()
            if any(hint in lowered for hint in BLOCKED_HINTS):
                continue
            options.append(path)
    if not options:
        log.info("mischief: no Start Menu shortcuts found")
        return None
    preferred = [
        item for item in options if any(hint in item.stem.lower() for hint in PREFERRED)
    ]
    pool = preferred if preferred and _rng.random() < 0.7 else options
    shortcut = _rng.choice(pool)
    try:
        os.startfile(str(shortcut))  # type: ignore[attr-defined] - Windows only
    except OSError as exc:
        log.warning("mischief: could not open %s: %s", shortcut.stem, exc)
        return None
    log.info("mischief: opened %s", shortcut.stem)
    return shortcut.stem


__all__ = ["close_active_window", "open_random_app"]
