"""Settings and skin loading for the Android build.

Skins are the same JSON files the desktop app uses.  When the app is packaged
``build_assets.py`` copies them into ``android/assets/skins``; running from the
repository also finds ``../skins``.  If nothing is found a built-in cat is used
so the app never starts without a cat.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("catmaous")

FALLBACK_SKIN: dict = {
    "name": "Miso",
    "name_ar": "ميسو",
    "body": "#f2b268",
    "belly": "#fff3e2",
    "muzzle": "#ffe9d2",
    "stripe": "#d1853f",
    "ear_inner": "#ff9fb4",
    "nose": "#ff8aa1",
    "iris": "#7d5a3c",
    "pattern": "tabby",
    "ear_style": "pointy",
    "eye_style": "sparkle",
    "tail_style": "curly",
}

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent


def skin_dirs() -> list[Path]:
    return [
        APP_DIR / "assets" / "skins",
        APP_DIR.parent / "skins",
        Path.home() / ".local" / "share" / "cat-maous" / "skins",
    ]


def load_skins() -> dict[str, dict]:
    """Return ``{skin_id: skin}`` sorted by display name."""
    skins: dict[str, dict] = {}
    for directory in skin_dirs():
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            if path.name.startswith("_"):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                log.warning("skipping skin %s: %s", path, exc)
                continue
            if not isinstance(raw, dict):
                continue
            skin = dict(FALLBACK_SKIN)
            skin.update({key: value for key, value in raw.items() if not isinstance(value, (list, dict))})
            skin["id"] = path.stem
            skin["name"] = str(skin.get("name") or path.stem.title())
            skins[path.stem] = skin
    if not skins:
        skins["miso"] = dict(FALLBACK_SKIN, id="miso")
    return dict(sorted(skins.items(), key=lambda item: str(item[1].get("name", "")).lower()))


def settings_path(user_data_dir: str | None) -> Path:
    if user_data_dir:
        return Path(user_data_dir) / "settings.json"
    return Path.home() / ".cat-maous-android.json"


def load_settings(user_data_dir: str | None) -> dict:
    path = settings_path(user_data_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(user_data_dir: str | None, settings: dict) -> None:
    path = settings_path(user_data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        log.warning("could not save settings: %s", exc)
