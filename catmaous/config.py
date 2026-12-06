"""Configuration loading, validation and persistence for Cat Maous."""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

APP_ID = "cat-maous"
APP_NAME = "قط ماوس"
APP_NAME_EN = "Cat Maous"

def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else None


def _home_paths() -> tuple[Path, Path, Path]:
    """Where settings, data and logs live on this platform."""
    if sys.platform.startswith("win"):
        roaming = _env_path("APPDATA") or (Path.home() / "AppData" / "Roaming")
        local = _env_path("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
        return roaming, local, local
    if sys.platform == "darwin":
        support = Path.home() / "Library" / "Application Support"
        return support, support, Path.home() / "Library" / "Logs"
    config_home = _env_path("XDG_CONFIG_HOME") or (Path.home() / ".config")
    data_home = _env_path("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    state_home = _env_path("XDG_STATE_HOME") or (Path.home() / ".local" / "state")
    return config_home, data_home, state_home


CONFIG_HOME, DATA_HOME, STATE_HOME = _home_paths()

CONFIG_PATH = CONFIG_HOME / APP_ID / "config.json"
USER_SKINS_DIR = DATA_HOME / APP_ID / "skins"
LOG_PATH = STATE_HOME / APP_ID / "cat-maous.log"

def _bundled_skins_dir() -> Path:
    candidates: list[Path] = []
    override = os.environ.get("CAT_MAOUS_SKINS")
    if override:
        candidates.append(Path(override).expanduser())
    # A PyInstaller bundle keeps its data next to the executable (onedir) or
    # under ``sys._MEIPASS`` (onefile).
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "skins")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "skins")
    repository = Path(__file__).resolve().parent.parent / "skins"
    candidates.append(repository)
    try:
        import site

        user_base = Path(site.getuserbase())
        candidates.append(user_base / "share" / "cat-maous" / "skins")
    except Exception:  # noqa: BLE001 - site may be unavailable in frozen builds
        pass
    candidates.append(Path(sys.prefix) / "share" / "cat-maous" / "skins")
    candidates.append(Path("/usr/local/share/cat-maous/skins"))
    candidates.append(Path("/usr/share/cat-maous/skins"))
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return repository


BUNDLED_SKINS_DIR = _bundled_skins_dir()

MODES = ("mix", "follow", "wander")
MOUSE_SOURCES = ("auto", "kwin", "x11", "off")
OVERLAY_TYPES = ("notification", "dock", "tooltip")


@dataclass
class Config:
    """User-facing settings.

    ``meows`` is kept for the recorded sound files, and ``mischief`` lets the
    cat surprise you now and then (meow, walk up to you, open or close an app).

    Every value is clamped by :func:`normalise` before use, so a hand-edited
    config file can never break the application.
    """

    skin: str = "miso"
    mode: str = "mix"
    size: int = 120
    speed: float = 1.0
    randomness: float = 0.55
    follow_distance: int = 95
    opacity: float = 1.0
    sleep_after: int = 60
    cross_screen: bool = True
    show_shadow: bool = True
    meows: bool = True  # reserved for the recorded sound files
    mischief: bool = True
    play: bool = True
    fps: int = 60
    mouse: str = "auto"
    overlay_type: str = "notification"
    always_on_top: bool = True

    def copy(self) -> "Config":
        return replace(self)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalise(raw: dict[str, Any]) -> Config:
    cfg = Config()
    values = asdict(cfg)

    for key in values:
        if key not in raw:
            continue
        value = raw[key]
        default = values[key]
        if isinstance(default, bool):
            if isinstance(value, bool):
                values[key] = value
            elif isinstance(value, str):
                values[key] = value.strip().lower() in {"1", "true", "yes", "on"}
        elif isinstance(default, int):
            values[key] = int(round(_number(value, default)))
        elif isinstance(default, float):
            values[key] = _number(value, default)
        elif isinstance(default, str):
            if isinstance(value, str):
                values[key] = value.strip()

    values["size"] = int(_clamp(values["size"], 48, 280))
    values["speed"] = _clamp(values["speed"], 0.25, 3.0)
    values["randomness"] = _clamp(values["randomness"], 0.0, 1.0)
    values["follow_distance"] = int(_clamp(values["follow_distance"], 20, 400))
    values["opacity"] = _clamp(values["opacity"], 0.15, 1.0)
    values["sleep_after"] = int(_clamp(values["sleep_after"], 5, 900))
    values["fps"] = int(_clamp(values["fps"], 20, 60))

    if values["mode"] not in MODES:
        values["mode"] = "mix"
    if values["mouse"] not in MOUSE_SOURCES:
        values["mouse"] = "auto"
    if values["overlay_type"] not in OVERLAY_TYPES:
        values["overlay_type"] = "notification"
    if not values["skin"] or "/" in values["skin"] or "\\" in values["skin"]:
        values["skin"] = "miso"

    return Config(**values)


def load_config(path: Path | None = None) -> tuple[Config, Path]:
    path = Path(path) if path else CONFIG_PATH
    if not path.exists():
        cfg = Config()
        save_config(cfg, path)
        return cfg, path

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("root of config file is not a JSON object")
    except Exception as exc:  # noqa: BLE001 - user edited file must never crash us
        log.warning("could not read %s (%s); using defaults", path, exc)
        return Config(), path

    return normalise(raw), path


def save_config(cfg: Config, path: Path | None = None) -> None:
    path = Path(path) if path else CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(cfg), indent=2, ensure_ascii=False) + "\n"
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, path)
    except OSError as exc:
        log.error("could not save config to %s: %s", path, exc)


def config_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
