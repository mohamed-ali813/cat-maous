"""System tray icon and quick actions."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from .config import Config
from .settings import make_tray_icon

MODE_NAMES = (
    ("mix", "مزيج ذكي"),
    ("follow", "يتبع المؤشر"),
    ("wander", "يتجوّل وحده"),
)


class TrayIcon(QObject):
    settingsRequested = pyqtSignal()
    quitRequested = pyqtSignal()
    skinSelected = pyqtSignal(str)
    modeSelected = pyqtSignal(str)
    visibleChanged = pyqtSignal(bool)
    reloadRequested = pyqtSignal()
    toyRequested = pyqtSignal()

    def __init__(self, config: Config, skins: dict[str, dict]) -> None:
        super().__init__()
        self._config = config
        self._skins = skins
        self._tray = QSystemTrayIcon(make_tray_icon(self._current_skin()), None)
        self._tray.setToolTip("قط ماوس")
        self._tray.activated.connect(self._on_activated)

        self._visible = True

        self._menu = QMenu()
        self._menu.setLayoutDirection(self._menu.layoutDirection())
        self._build_menu()
        self._tray.setContextMenu(self._menu)

    # ------------------------------------------------------------------- menu
    def _current_skin(self) -> dict:
        return self._skins.get(self._config.skin) or next(iter(self._skins.values()), {})

    def _build_menu(self) -> None:
        self._menu.clear()

        header = QAction("🐾 قط ماوس", self._menu)
        header.setEnabled(False)
        self._menu.addAction(header)
        self._menu.addSeparator()

        settings_action = QAction("الإعدادات…", self._menu)
        settings_action.triggered.connect(self.settingsRequested.emit)
        self._menu.addAction(settings_action)

        self._visibility_action = QAction(
            "إخفاء القطة" if self._visible else "إظهار القطة", self._menu
        )
        self._visibility_action.setCheckable(True)
        self._visibility_action.setChecked(self._visible)
        self._visibility_action.toggled.connect(self._on_visibility_toggled)
        self._menu.addAction(self._visibility_action)

        self._menu.addSeparator()

        skin_menu = self._menu.addMenu("الشكل")
        self._skin_group = QActionGroup(self._menu)
        self._skin_group.setExclusive(True)
        for skin_id, skin in self._skins.items():
            label = f"{skin.get('name_ar') or skin_id}  ·  {skin.get('name') or skin_id}"
            action = QAction(label, self._menu)
            action.setCheckable(True)
            action.setChecked(skin_id == self._config.skin)
            action.setData(skin_id)
            action.triggered.connect(lambda _checked=False, sid=skin_id: self.skinSelected.emit(sid))
            self._skin_group.addAction(action)
            skin_menu.addAction(action)

        mode_menu = self._menu.addMenu("الحركة")
        self._mode_group = QActionGroup(self._menu)
        self._mode_group.setExclusive(True)
        for mode, label in MODE_NAMES:
            action = QAction(label, self._menu)
            action.setCheckable(True)
            action.setChecked(mode == self._config.mode)
            action.setData(mode)
            action.triggered.connect(lambda _checked=False, value=mode: self.modeSelected.emit(value))
            self._mode_group.addAction(action)
            mode_menu.addAction(action)

        self._menu.addSeparator()

        self._toy_action = QAction("🧶 كرة صوف (إهداء / سحب)", self._menu)
        self._toy_action.triggered.connect(self.toyRequested.emit)
        self._menu.addAction(self._toy_action)

        self._menu.addSeparator()

        reload_action = QAction("إعادة تحميل الأشكال", self._menu)
        reload_action.triggered.connect(self.reloadRequested.emit)
        self._menu.addAction(reload_action)

        quit_action = QAction("خروج", self._menu)
        quit_action.triggered.connect(self.quitRequested.emit)
        self._menu.addAction(quit_action)

    def refresh(self, config: Config, skins: dict[str, dict]) -> None:
        self._config = config
        self._skins = skins
        self._build_menu()
        self._tray.setContextMenu(self._menu)
        self.set_visible_state(self._visible)
        self.set_icon(skins.get(config.skin) or self._current_skin())
        self._tray.setToolTip(f"قط ماوس — {self._current_skin().get('name_ar', '')}")

    # ------------------------------------------------------------------ state
    def set_icon(self, skin: dict) -> None:
        self._tray.setIcon(make_tray_icon(skin))

    def set_visible_state(self, visible: bool) -> None:
        self._visible = visible
        if hasattr(self, "_visibility_action"):
            self._visibility_action.blockSignals(True)
            self._visibility_action.setChecked(visible)
            self._visibility_action.setText("إخفاء القطة" if visible else "إظهار القطة")
            self._visibility_action.blockSignals(False)

    def _on_visibility_toggled(self, visible: bool) -> None:
        self._visible = visible
        self._visibility_action.setText("إخفاء القطة" if visible else "إظهار القطة")
        self.visibleChanged.emit(visible)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.settingsRequested.emit()

    def show(self) -> None:
        self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def message(self, title: str, text: str) -> None:
        try:
            self._tray.showMessage(title, text, self._tray.icon(), 4000)
        except Exception:  # noqa: BLE001 - notifications are best-effort
            pass
