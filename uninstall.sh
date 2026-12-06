#!/usr/bin/env bash
# Cat Maous — remove the installed app.  Your settings and own skins are kept
# unless you pass --purge.
set -euo pipefail

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"

PURGE=0
for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        -h|--help)
            sed -n '2,4p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "خيار غير معروف: $arg" >&2; exit 2 ;;
    esac
done

APP_DIR="$DATA_HOME/cat-maous"
WRAPPER="$BIN_DIR/cat-maous"

# Stop a running copy first (it ignores a plain kill of its socket otherwise).
if [ -x "$WRAPPER" ]; then
    "$WRAPPER" --quit >/dev/null 2>&1 || true
    sleep 0.4
fi

rm -f "$WRAPPER"
rm -f "$DATA_HOME/applications/cat-maous.desktop"
rm -f "$CONFIG_HOME/autostart/cat-maous.desktop"
rm -f "$DATA_HOME/icons/hicolor/scalable/apps/cat-maous.svg"

if [ "$PURGE" = 1 ]; then
    rm -rf "$APP_DIR" "$CONFIG_HOME/cat-maous" "$STATE_HOME/cat-maous"
    echo "تمت إزالة البرنامج وكل إعداداتك."
else
    # Keep user skins even though the bundled copy goes away.
    rm -rf "$APP_DIR/lib" "$APP_DIR/app-skins"
    echo "تمت إزالة البرنامج. بقيت إعداداتك في $CONFIG_HOME/cat-maous"
    [ -d "$APP_DIR/skins" ] && echo "وأشكالك في $APP_DIR/skins"
fi

command -v gtk-update-icon-cache >/dev/null 2>&1 &&
    gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
command -v update-desktop-database >/dev/null 2>&1 &&
    update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
command -v kbuildsycoca6 >/dev/null 2>&1 &&
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
