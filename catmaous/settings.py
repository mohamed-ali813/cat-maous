"""Arabic settings dialog with a live, animated cat preview."""

from __future__ import annotations

import math
import sys
from dataclasses import asdict

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .config import Config, normalise, save_config
from .motion import Pose
from .painter import CatPainter
from .skins import ensure_user_skins_dir

MODE_LABELS = (
    ("mix", "مزيج ذكي — يتبع المؤشر ويتجوّل"),
    ("follow", "يتبع المؤشر دائمًا"),
    ("wander", "يتجوّل وحده في الشاشات"),
)
MOUSE_LABELS = (
    ("auto", "تلقائي (مستحسن)"),
    ("kwin", "سكربت كِوين (Wayland)"),
    ("x11", "إكس 11 (QCursor)"),
    ("off", "بدون تتبّع المؤشّر"),
)
if not sys.platform.startswith("linux"):
    # On Windows and macOS only the Qt poller exists, so do not offer the
    # Linux-only sources as if they were choices.
    MOUSE_LABELS = tuple(item for item in MOUSE_LABELS if item[0] not in {"kwin", "x11"})
MODE_HINTS = {
    "mix": "يجلس بهدوء، يتبع المؤشر عند حركته، ويعود للتجوال بعد ذلك.",
    "follow": "يلاحق مؤشر الفأرة باستمرار ويستريح عندما يتوقف.",
    "wander": "يتنقّل عشوائيًا بين الشاشات وكأنه يستكشف المكان.",
}


class SliderField(QWidget):
    """A slider with a live value label, e.g. «120 بكسل»."""

    valueChanged = pyqtSignal(int)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str = "",
        divisor: float = 1.0,
        decimals: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._divisor = divisor
        self._suffix = suffix
        self._decimals = decimals

        self.slider = QSlider(Qt.Orientation.Horizontal)
        # The dialog is right-to-left, and Qt mirrors sliders in RTL: dragging
        # right would *lower* the value.  Keep the track low → high left → right.
        self.slider.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(max(1, (maximum - minimum) // 10))
        self.slider.valueChanged.connect(self._on_change)

        self.value_label = QLabel()
        self.value_label.setMinimumWidth(82)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setObjectName("valueLabel")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.value_label, 0)
        self._refresh_label(value)

    def _on_change(self, value: int) -> None:
        self._refresh_label(value)
        self.valueChanged.emit(value)

    def _refresh_label(self, value: int) -> None:
        shown = value / self._divisor
        if self._decimals:
            text = f"{shown:.{self._decimals}f}"
        else:
            text = f"{int(round(shown))}"
        self.value_label.setText(f"{text} {self._suffix}".strip())

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, value: int) -> None:  # noqa: N802 - Qt naming
        self.slider.setValue(int(value))


class CatPreview(QWidget):
    """Small animated stage showing the selected skin."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._skin: dict = {}
        self._show_shadow = True
        self._time = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def set_skin(self, skin: dict, show_shadow: bool = True) -> None:
        self._skin = skin
        self._show_shadow = show_shadow
        self.update()

    def _tick(self) -> None:
        self._time += 0.033
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._skin:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0.0, QColor("#fffaf3"))
            gradient.setColorAt(1.0, QColor("#f6e6d4"))
            painter.setPen(QColor(255, 255, 255, 120))
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, 20, 20)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 55))
            center_x = rect.center().x()
            painter.drawEllipse(QPointF(center_x, rect.bottom() - 30), 92, 14)

            size = min(rect.height() * 0.74, rect.width() * 0.42)
            phase = self._time % 4.7
            blink = 0.0
            if phase < 0.17:
                blink = math.sin(math.pi * phase / 0.17)
            pose = Pose(
                time=self._time,
                state="sit",
                sit=1.0,
                tail_phase=self._time * 1.6,
                head_tilt=math.sin(self._time * 0.75) * 1.6,
                look_x=math.sin(self._time * 0.55) * 0.30,
                look_y=-0.12 + math.sin(self._time * 0.9) * 0.05,
                blink=blink,
            )
            cat = CatPainter(self._skin, self._show_shadow)
            cat.draw(
                painter,
                QPointF(rect.center().x(), rect.bottom() - 18),
                size,
                pose,
            )
        finally:
            painter.end()


class SettingsDialog(QDialog):
    saved = pyqtSignal(object)  # Config

    def __init__(self, config: Config, skins: dict[str, dict], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._skins = skins
        self.setWindowTitle("إعدادات قط ماوس")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(560)
        self.resize(590, 800)
        self.setModal(False)
        self._build_ui()
        self._load_values(config)
        self._apply_style()

    # ------------------------------------------------------------------- build
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        title = QLabel("إعدادات قط ماوس")
        title_font = QFont()
        title_font.setPixelSize(25)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(title)

        subtitle = QLabel("اجعله بحجمك المفضّل، واختَر شخصيته وشكله")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setObjectName("subtitle")
        outer.addWidget(subtitle)

        self.preview = CatPreview()
        outer.addWidget(self.preview)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 2, 8, 8)
        content_layout.setSpacing(12)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # ---------------------------------------------------------- appearance
        appearance = QGroupBox("الشكل والمظهر")
        form = QFormLayout(appearance)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.skin_combo = QComboBox()
        self.skin_combo.setMinimumWidth(260)
        self.skin_combo.currentIndexChanged.connect(self._sync_preview)
        form.addRow("شكل القطة", self.skin_combo)

        self.size_field = SliderField(48, 280, 120, "بكسل")
        self.size_field.valueChanged.connect(self._sync_preview)
        form.addRow("الحجم", self.size_field)

        self.opacity_field = SliderField(30, 100, 100, "%")
        form.addRow("الشفافية", self.opacity_field)

        self.shadow_check = QCheckBox("إضافة ظل ناعم تحت القطة")
        self.shadow_check.toggled.connect(self._sync_preview)
        form.addRow("", self.shadow_check)

        content_layout.addWidget(appearance)

        # -------------------------------------------------------------- motion
        motion = QGroupBox("الحركة والشخصية")
        form = QFormLayout(motion)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.mode_combo = QComboBox()
        for value, label in MODE_LABELS:
            self.mode_combo.addItem(label, value)
        self.mode_combo.currentIndexChanged.connect(self._sync_mode_hint)
        form.addRow("نمط الحركة", self.mode_combo)

        self.mode_hint = QLabel("")
        self.mode_hint.setObjectName("hint")
        self.mode_hint.setWordWrap(True)
        form.addRow("", self.mode_hint)

        self.speed_field = SliderField(25, 300, 100, "×", divisor=100.0, decimals=2)
        form.addRow("السرعة", self.speed_field)

        self.randomness_field = SliderField(0, 100, 55, "%")
        form.addRow("العشوائية", self.randomness_field)

        self.distance_field = SliderField(20, 400, 95, "بكسل")
        form.addRow("مسافة التوقّف عن المؤشر", self.distance_field)

        self.cross_screen_check = QCheckBox("السماح له بالتنقّل بين الشاشات")
        form.addRow("", self.cross_screen_check)

        content_layout.addWidget(motion)

        # ------------------------------------------------------------- mischief
        mischief = QGroupBox("التصرفات المفاجئة")
        form = QFormLayout(mischief)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.mischief_check = QCheckBox("دعه يفعل أشياء غير متوقّعة من حين لآخر")
        form.addRow("", self.mischief_check)

        mischief_hint = QLabel(
            "عندما يجلس بلا عمل قد يموء بصوت عالٍ، أو يأتي أمامك ويحدّق، "
            "أو يفتح تطبيقًا عشوائيًا أو يغلق النافذة التي تعمل عليها فجأة. "
            "أطفئ هذا الخيار إن أزعجك."
        )
        mischief_hint.setObjectName("hint")
        mischief_hint.setWordWrap(True)
        form.addRow("", mischief_hint)


        self.play_check = QCheckBox("اللعب مع المؤشر والكرة")
        form.addRow("", self.play_check)

        content_layout.addWidget(mischief)

        # ------------------------------------------------------------ advanced
        advanced = QGroupBox("متقدّم")
        form = QFormLayout(advanced)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.mouse_combo = QComboBox()
        for value, label in MOUSE_LABELS:
            self.mouse_combo.addItem(label, value)
        form.addRow("مصدر حركة المؤشر", self.mouse_combo)

        self.fps_combo = QComboBox()
        for fps in (30, 45, 60):
            self.fps_combo.addItem(f"{fps} إطار/ثانية", fps)
        form.addRow("معدّل الرسم", self.fps_combo)

        self.sleep_field = SliderField(5, 300, 60, "ثانية")
        form.addRow("ينام بعد سكون", self.sleep_field)

        open_button = QPushButton("فتح مجلد الأشكال")
        open_button.setObjectName("secondaryButton")
        open_button.clicked.connect(self._open_skins_folder)
        form.addRow("", open_button)

        skins_hint = QLabel(
            "أضف ملف JSON جديد إلى المجلد وسيظهر هنا تلقائيًا دون إعادة التشغيل."
        )
        skins_hint.setObjectName("hint")
        skins_hint.setWordWrap(True)
        form.addRow("", skins_hint)

        content_layout.addWidget(advanced)
        # The surprise controls are the newest thing here: keep them visible
        # without scrolling.
        content_layout.removeWidget(mischief)
        content_layout.insertWidget(1, mischief)
        content_layout.addStretch(1)

        # -------------------------------------------------------------- buttons
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.reset_button = QPushButton("استعادة الافتراضي")
        self.reset_button.setObjectName("secondaryButton")
        self.reset_button.clicked.connect(self._reset_defaults)
        self.cancel_button = QPushButton("إلغاء")
        self.cancel_button.setObjectName("secondaryButton")
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton("حفظ")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)

        self.status_label = QLabel("")
        self.status_label.setObjectName("statusLabel")
        buttons.addWidget(self.reset_button)
        buttons.addWidget(self.status_label)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        outer.addLayout(buttons)

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QDialog { background: #fdf7f0; }
            QLabel#subtitle { color: #8a7264; font-size: 13px; }
            QLabel#hint { color: #9a8577; font-size: 11px; }
            QLabel#valueLabel { color: #7a5a45; font-weight: 600; font-size: 12px; }
            QLabel#statusLabel { color: #4f8a5b; font-weight: 600; font-size: 12px; }
            QGroupBox {
                background: rgba(255, 255, 255, 170);
                border: 1px solid #ecdccd;
                border-radius: 14px;
                margin-top: 16px;
                padding: 14px 14px 10px 14px;
                font-weight: 700;
                color: #6b4f3e;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top right;
                padding: 0 8px;
                color: #b5673f;
            }
            QComboBox, QSpinBox {
                background: #fffdfb;
                border: 1px solid #e6d3c2;
                border-radius: 9px;
                padding: 6px 10px;
                min-height: 24px;
                color: #4f3c31;
            }
            QComboBox::drop-down { border: none; width: 24px; }
            QComboBox QAbstractItemView {
                background: #fffdfb;
                selection-background-color: #f6dcc9;
                selection-color: #4f3c31;
                border-radius: 8px;
            }
            QCheckBox { color: #5b463a; spacing: 8px; }
            QSlider::groove:horizontal {
                height: 7px;
                border-radius: 3px;
                background: #f0dfd0;
            }
            QSlider::sub-page:horizontal {
                background: #e79a6a;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                width: 18px;
                margin: -6px 0;
                border-radius: 9px;
                background: #fffaf5;
                border: 2px solid #dd8b58;
            }
            QPushButton {
                border-radius: 10px;
                padding: 9px 18px;
                font-weight: 600;
            }
            QPushButton#primaryButton {
                background: #e38f5d;
                color: #fffaf5;
                border: 1px solid #d5814f;
            }
            QPushButton#primaryButton:hover { background: #ec9d6d; }
            QPushButton#secondaryButton {
                background: #fffaf5;
                color: #7a5a45;
                border: 1px solid #e6d3c2;
            }
            QPushButton#secondaryButton:hover { background: #fbeee2; }
            QScrollArea { background: transparent; }
            QScrollBar:vertical { width: 9px; background: transparent; }
            QScrollBar::handle:vertical {
                background: #e2cbb8; border-radius: 4px; min-height: 30px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            """
        )

    # ------------------------------------------------------------------ values
    def _load_values(self, config: Config) -> None:
        self._reload_skins(config.skin)

        index = self.mode_combo.findData(config.mode)
        self.mode_combo.setCurrentIndex(max(0, index))
        self._sync_mode_hint()

        self.size_field.setValue(config.size)
        self.speed_field.setValue(int(round(config.speed * 100)))
        self.randomness_field.setValue(int(round(config.randomness * 100)))
        self.distance_field.setValue(config.follow_distance)
        self.opacity_field.setValue(int(round(config.opacity * 100)))
        self.sleep_field.setValue(config.sleep_after)
        self.cross_screen_check.setChecked(config.cross_screen)
        self.shadow_check.setChecked(config.show_shadow)
        self.mischief_check.setChecked(config.mischief)
        self.play_check.setChecked(config.play)

        index = self.mouse_combo.findData(config.mouse)
        self.mouse_combo.setCurrentIndex(max(0, index))
        index = self.fps_combo.findData(config.fps)
        self.fps_combo.setCurrentIndex(index if index >= 0 else 2)
        self._sync_preview()

    def _reload_skins(self, selected: str | None = None) -> None:
        current = selected or self.skin_combo.currentData() or self._config.skin
        self.skin_combo.blockSignals(True)
        self.skin_combo.clear()
        for skin_id, skin in self._skins.items():
            label = f"{skin.get('name_ar') or skin_id}  ·  {skin.get('name') or skin_id}"
            self.skin_combo.addItem(label, skin_id)
        index = self.skin_combo.findData(current)
        self.skin_combo.setCurrentIndex(index if index >= 0 else 0)
        self.skin_combo.blockSignals(False)

    def _current_skin(self) -> dict:
        skin_id = self.skin_combo.currentData()
        return self._skins.get(skin_id) or next(iter(self._skins.values()), {})

    def _sync_preview(self) -> None:
        self.preview.set_skin(self._current_skin(), self.shadow_check.isChecked())

    def _sync_mode_hint(self) -> None:
        mode = self.mode_combo.currentData() or "mix"
        self.mode_hint.setText(MODE_HINTS.get(mode, ""))

    def _reset_defaults(self) -> None:
        defaults = Config()
        self._reload_skins(defaults.skin)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(defaults.mode)))
        self._sync_mode_hint()
        self.size_field.setValue(defaults.size)
        self.speed_field.setValue(int(defaults.speed * 100))
        self.randomness_field.setValue(int(defaults.randomness * 100))
        self.distance_field.setValue(defaults.follow_distance)
        self.opacity_field.setValue(int(defaults.opacity * 100))
        self.sleep_field.setValue(defaults.sleep_after)
        self.cross_screen_check.setChecked(defaults.cross_screen)
        self.shadow_check.setChecked(defaults.show_shadow)
        self.mischief_check.setChecked(defaults.mischief)
        self.play_check.setChecked(defaults.play)
        self.mouse_combo.setCurrentIndex(max(0, self.mouse_combo.findData(defaults.mouse)))
        self.fps_combo.setCurrentIndex(2)
        self._sync_preview()

    def _open_skins_folder(self) -> None:
        path = ensure_user_skins_dir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _save(self) -> None:
        raw = asdict(self._config)
        raw.update(
            skin=str(self.skin_combo.currentData() or "miso"),
            mode=str(self.mode_combo.currentData() or "mix"),
            size=self.size_field.value(),
            speed=self.speed_field.value() / 100.0,
            randomness=self.randomness_field.value() / 100.0,
            follow_distance=self.distance_field.value(),
            opacity=self.opacity_field.value() / 100.0,
            sleep_after=self.sleep_field.value(),
            cross_screen=self.cross_screen_check.isChecked(),
            show_shadow=self.shadow_check.isChecked(),
            mischief=self.mischief_check.isChecked(),
            play=self.play_check.isChecked(),
            fps=int(self.fps_combo.currentData() or 60),
            mouse=str(self.mouse_combo.currentData() or "auto"),
        )
        config = normalise(raw)
        save_config(config)
        self._config = config
        self.saved.emit(config)
        # Stay open so the change can be seen live and tweaked further.
        self._flash_saved()

    def _flash_saved(self) -> None:
        self.status_label.setText("✓ تم الحفظ")
        if not hasattr(self, "_status_timer"):
            self._status_timer = QTimer(self)
            self._status_timer.setSingleShot(True)
            self._status_timer.timeout.connect(lambda: self.status_label.setText(""))
        self._status_timer.start(2600)

    def refresh(self, config: Config, skins: dict[str, dict]) -> None:
        self._config = config
        self._skins = skins
        self._load_values(config)

    def set_skins(self, skins: dict[str, dict]) -> None:
        """Swap the skin list without touching the other, possibly unsaved, fields."""
        self._skins = skins
        self._reload_skins(self.skin_combo.currentData() or self._config.skin)
        self._sync_preview()


def make_app_icon(size: int = 64) -> QIcon:
    """A cute cat face icon used by the tray and the settings window."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        unit = size / 64.0
        painter.scale(unit, unit)

        body = QColor("#f4a950")
        inner = QColor("#ff9db1")

        # ears
        painter.setPen(QColor(0, 0, 0, 0))
        painter.setBrush(body)
        painter.drawPolygon(
            QPointF(14, 26), QPointF(17, 8), QPointF(31, 21)
        )
        painter.drawPolygon(
            QPointF(50, 26), QPointF(47, 8), QPointF(33, 21)
        )
        painter.setBrush(inner)
        painter.drawPolygon(QPointF(18, 22), QPointF(20, 13), QPointF(27, 21))
        painter.drawPolygon(QPointF(46, 22), QPointF(44, 13), QPointF(37, 21))

        painter.setPen(QColor("#8a5a33"))
        painter.setBrush(body)
        painter.drawEllipse(QPointF(32, 36), 24, 21)

        # muzzle
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#fff3e2"))
        painter.drawEllipse(QPointF(25, 43), 10, 7)
        painter.drawEllipse(QPointF(39, 43), 10, 7)

        # eyes
        painter.setBrush(QColor("#2a2026"))
        painter.drawEllipse(QPointF(24, 33), 3.1, 3.6)
        painter.drawEllipse(QPointF(40, 33), 3.1, 3.6)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QPointF(23, 31.7), 1.1, 1.2)
        painter.drawEllipse(QPointF(39, 31.7), 1.1, 1.2)

        # nose + mouth
        painter.setBrush(QColor("#ff8aa1"))
        painter.drawEllipse(QPointF(32, 40), 2.4, 1.8)
        painter.setPen(QColor("#8a5a33"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(29, 40, 6, 5), 200 * 16, 140 * 16)

        # whiskers
        painter.setPen(QColor(138, 106, 88, 190))
        painter.drawLine(QPointF(11, 39), QPointF(21, 41))
        painter.drawLine(QPointF(10, 44), QPointF(21, 44))
        painter.drawLine(QPointF(53, 39), QPointF(43, 41))
        painter.drawLine(QPointF(54, 44), QPointF(43, 44))
    finally:
        painter.end()
    return QIcon(pixmap)


def make_tray_icon(skin: dict, size: int = 64) -> QIcon:
    """Tray icon tinted with the active skin's colours."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        unit = size / 64.0
        painter.scale(unit, unit)
        body = QColor(skin.get("body") or "#f4a950")
        outline = QColor(skin.get("outline") or body.darker(150).name())
        inner = QColor(skin.get("ear_inner") or "#ff9db1")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(body)
        painter.drawPolygon(QPointF(14, 26), QPointF(17, 8), QPointF(31, 21))
        painter.drawPolygon(QPointF(50, 26), QPointF(47, 8), QPointF(33, 21))
        painter.setBrush(inner)
        painter.drawPolygon(QPointF(18, 22), QPointF(20, 13), QPointF(27, 21))
        painter.drawPolygon(QPointF(46, 22), QPointF(44, 13), QPointF(37, 21))

        painter.setPen(outline)
        painter.setBrush(body)
        painter.drawEllipse(QPointF(32, 36), 24, 21)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(skin.get("muzzle") or "#fff3e2"))
        painter.drawEllipse(QPointF(25, 43), 10, 7)
        painter.drawEllipse(QPointF(39, 43), 10, 7)

        iris = QColor(skin.get("iris") or "#6b4f3a")
        painter.setBrush(iris)
        painter.drawEllipse(QPointF(24, 33), 3.4, 4.0)
        painter.drawEllipse(QPointF(40, 33), 3.4, 4.0)
        painter.setBrush(QColor("#2a2026"))
        painter.drawEllipse(QPointF(24, 33), 1.6, 2.6)
        painter.drawEllipse(QPointF(40, 33), 1.6, 2.6)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QPointF(23, 31.7), 1.2, 1.3)
        painter.drawEllipse(QPointF(39, 31.7), 1.2, 1.3)

        painter.setBrush(QColor(skin.get("nose") or "#ff8aa1"))
        painter.drawEllipse(QPointF(32, 40), 2.4, 1.8)
        painter.setPen(outline)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(29, 40, 6, 5), 200 * 16, 140 * 16)

        painter.setPen(QColor(138, 106, 88, 190))
        painter.drawLine(QPointF(11, 39), QPointF(21, 41))
        painter.drawLine(QPointF(10, 44), QPointF(21, 44))
        painter.drawLine(QPointF(53, 39), QPointF(43, 41))
        painter.drawLine(QPointF(54, 44), QPointF(43, 44))
    finally:
        painter.end()
    return QIcon(pixmap)
