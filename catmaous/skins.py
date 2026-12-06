"""Cat skin loading.

A skin is a plain JSON file with colours and a handful of shape options.  All
fields are optional: missing values are filled from ``DEFAULT_SKIN``.  Skins
are loaded from the bundled ``skins/`` directory and from
``~/.local/share/cat-maous/skins/`` (user skins win when ids collide).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .config import BUNDLED_SKINS_DIR, USER_SKINS_DIR

log = logging.getLogger(__name__)

DEFAULT_SKIN: dict[str, Any] = {
    "name": "Kitty",
    "name_ar": "قطة",
    "body": "#f6b26b",
    "body_dark": "#d98e3f",
    "body_light": "",
    "belly": "#fff1dc",
    "muzzle": "#fff6e8",
    "stripe": "#d47a2a",
    "ear_inner": "#ff9fb4",
    "nose": "#ff8aa1",
    "blush": "#ff9db2",
    "iris": "#6b4f3a",
    "pupil": "#2a2026",
    "eye_shine": "#ffffff",
    "paw": "",
    "tail_tip": "",
    "collar": "",
    "bell": "#ffd166",
    "whisker": "#8a6a58",
    "outline": "",
    "pattern": "tabby",
    "accent1": "#f0f0f0",
    "accent2": "#3f3a3f",
    "ear_style": "pointy",
    "eye_style": "sparkle",
    "tail_style": "curly",
    "style": "smooth",
    "pixel_rows": 0,
    "fluffy": False,
    "size_scale": 1.0,
}

PATTERNS = ("none", "tabby", "tuxedo", "calico", "spots", "mask", "points")
EAR_STYLES = ("pointy", "round", "tufted")
EYE_STYLES = ("round", "sparkle", "sleepy")
TAIL_STYLES = ("curly", "upright", "fluffy", "straight")
STYLES = ("smooth", "pixel", "pixel-hd", "pixel-noir")


def _sanitise(skin_id: str, raw: dict[str, Any]) -> dict[str, Any]:
    skin = dict(DEFAULT_SKIN)
    skin.update({key: value for key, value in raw.items() if key in DEFAULT_SKIN})
    skin["id"] = skin_id
    skin["name"] = str(skin["name"] or skin_id.title())
    if not skin.get("name_ar"):
        skin["name_ar"] = skin["name"]

    for key in ("pattern", "ear_style", "eye_style", "tail_style", "style"):
        allowed = {
            "pattern": PATTERNS,
            "ear_style": EAR_STYLES,
            "eye_style": EYE_STYLES,
            "tail_style": TAIL_STYLES,
            "style": STYLES,
        }[key]
        if skin[key] not in allowed:
            skin[key] = DEFAULT_SKIN[key]

    try:
        skin["size_scale"] = max(0.7, min(1.35, float(skin["size_scale"])))
    except (TypeError, ValueError):
        skin["size_scale"] = 1.0
    skin["fluffy"] = bool(skin["fluffy"])
    for key in (
        "body", "body_dark", "body_light", "belly", "muzzle", "stripe", "ear_inner", "nose",
        "blush", "iris", "pupil", "eye_shine", "paw", "tail_tip", "collar",
        "bell", "whisker", "outline", "accent1", "accent2",
    ):
        skin[key] = str(skin[key] or "")
    return skin


def _read_dir(directory: Path) -> dict[str, dict[str, Any]]:
    skins: dict[str, dict[str, Any]] = {}
    if not directory.is_dir():
        return skins
    for path in sorted(directory.glob("*.json")):
        if path.name.startswith("_"):
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("skin file contains something other than an object")
        except Exception as exc:  # noqa: BLE001 - a bad skin must not kill the app
            log.warning("skipping skin %s: %s", path, exc)
            continue
        skins[path.stem] = _sanitise(path.stem, raw)
    return skins


def load_skins(extra_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return ``{skin_id: skin_dict}`` with bundled skins first, user skins last."""
    skins = _read_dir(BUNDLED_SKINS_DIR)
    skins.update(_read_dir(USER_SKINS_DIR))
    if extra_dir is not None:
        skins.update(_read_dir(Path(extra_dir)))
    if not skins:
        skins["miso"] = _sanitise("miso", {})
    return dict(sorted(skins.items(), key=lambda item: item[1]["name"].lower()))


def ensure_user_skins_dir() -> Path:
    """Create the user skins folder and drop a copy-me template inside it."""
    try:
        USER_SKINS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("could not create user skins directory: %s", exc)
        return USER_SKINS_DIR
    for name in ("_template.json", "README.md"):
        source = BUNDLED_SKINS_DIR / name
        target = USER_SKINS_DIR / name
        if source.is_file() and not target.exists():
            try:
                target.write_bytes(source.read_bytes())
            except OSError as exc:
                log.debug("could not seed %s: %s", target, exc)
    return USER_SKINS_DIR
