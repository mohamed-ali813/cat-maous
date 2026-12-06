"""Cat Maous for Android.

A Kivy app: the cat walks around the screen, comes to your finger, naps when
you leave it alone, and can be petted.  Pick a skin from the paw button.
"""

from __future__ import annotations

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Rectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

from catmaous_android import store
from catmaous_android.sprite import BASE, FEET_ROW, SpriteCat
from catmaous_android.world import CatWorld

ROWS = 30


class CatStage(Widget):
    """Draws the cat and keeps its world ticking."""

    def __init__(self, skins: dict[str, dict], skin_id: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.skins = skins
        self.skin_id = skin_id if skin_id in skins else next(iter(skins))
        self.sprite = SpriteCat(self.skins[self.skin_id], rows=ROWS)
        self.world = CatWorld(max(320, Window.width), max(320, Window.height), size=min(Window.width, Window.height) * 0.34)
        self._pool: list[tuple[Color, Rectangle]] = []
        self._shadow_color: Color | None = None
        self._shadow: Ellipse | None = None
        self._build_shadow()
        Clock.schedule_interval(self._tick, 1 / 30.0)

    # ------------------------------------------------------------------ canvas
    def _build_shadow(self) -> None:
        with self.canvas:
            self._shadow_color = Color(0.12, 0.08, 0.1, 0.10)
            self._shadow = Ellipse(pos=(0, 0), size=(0, 0))

    def _rectangle(self, index: int) -> Rectangle:
        while len(self._pool) <= index:
            with self.canvas:
                color = Color(1, 1, 1, 1)
                rect = Rectangle(pos=(0, 0), size=(0, 0))
            self._pool.append((color, rect))
        return self._pool[index][1]

    def set_skin(self, skin_id: str) -> None:
        if skin_id not in self.skins or skin_id == self.skin_id:
            return
        self.skin_id = skin_id
        self.sprite = SpriteCat(self.skins[skin_id], rows=ROWS)
        self._sync()

    # -------------------------------------------------------------------- loop
    def _tick(self, dt: float) -> None:
        self.world.update(dt)
        self._sync()

    def _sync(self) -> None:
        world = self.world
        cell = max(1.0, (world.size / ROWS) * float(self.sprite.skin.get("size_scale") or 1.0))
        grid = ROWS * cell
        feet_x, feet_y = world.pos
        left0 = feet_x - grid / 2
        bottom0 = feet_y - (FEET_ROW / BASE) * grid
        rects = self.sprite.rects(world.pose)
        for index, (gx, gy, width, color) in enumerate(rects):
            rect = self._rectangle(index)
            color_instruction = self._pool[index][0]
            color_instruction.rgba = (color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, 1.0)
            rect.pos = (left0 + gx * cell, bottom0 + (ROWS - gy - 1) * cell)
            rect.size = (width * cell, cell)
        for index in range(len(rects), len(self._pool)):
            self._pool[index][1].size = (0, 0)

        if self._shadow is not None:
            width = grid * 0.46
            height = max(4.0, cell * 2.2)
            self._shadow.pos = (feet_x - width / 2, feet_y - height / 2)
            self._shadow.size = (width, height)

    # ------------------------------------------------------------------- input
    def cat_hit(self, x: float, y: float) -> bool:
        world = self.world
        half = world.size * 0.42
        return (
            world.pos[0] - half <= x <= world.pos[0] + half
            and world.pos[1] - world.size * 0.95 <= y <= world.pos[1] + world.size * 0.08
        )

    def on_touch_down(self, touch) -> bool:
        y_top = Window.height - touch.y
        if self.cat_hit(touch.x, y_top):
            self.world.pet()
        else:
            self.world.touch(touch.x, y_top)
        return True

    def on_size(self, *args) -> None:
        self.world.resize(self.width, self.height)
        self.world.size = min(self.width, self.height) * 0.34
        self._sync()


class CatRoot(FloatLayout):
    def __init__(self, skins: dict[str, dict], skin_id: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.stage = CatStage(skins, skin_id)
        self.add_widget(self.stage)
        self.menu = Button(
            text="🐾",
            size_hint=(None, None),
            size=(dp(46), dp(46)),
            pos_hint={"right": 0.97, "top": 0.97},
            background_normal="",
            background_color=(1, 0.78, 0.58, 0.92),
            font_size=dp(20),
        )
        self.menu.bind(on_release=self._open_skins)
        self.add_widget(self.menu)

    def _open_skins(self, _button) -> None:
        content = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(8))
        scroll = ScrollView()
        listing = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        listing.bind(minimum_height=listing.setter("height"))
        for skin_id, skin in self.stage.skins.items():
            label = f"{skin.get('name_ar') or skin_id}  ·  {skin.get('name') or skin_id}"
            button = Button(text=label, size_hint_y=None, height=dp(44), font_size=dp(15))
            button.bind(
                on_release=lambda _btn, sid=skin_id: self._choose(sid)
            )
            listing.add_widget(button)
        scroll.add_widget(listing)
        content.add_widget(scroll)
        close = Button(text="إغلاق", size_hint_y=None, height=dp(44))
        content.add_widget(close)
        popup = Popup(title="اختر شكل القطة", content=content, size_hint=(0.85, 0.7))
        close.bind(on_release=popup.dismiss)
        self._popup = popup
        popup.open()

    def _choose(self, skin_id: str) -> None:
        self.stage.set_skin(skin_id)
        App.get_running_app().set_skin(skin_id)  # type: ignore[attr-defined]
        if getattr(self, "_popup", None) is not None:
            self._popup.dismiss()


class CatMaousApp(App):
    title = "قط ماوس"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.skins = store.load_skins()
        self.settings = store.load_settings(self.user_data_dir)
        self.skin_id = str(self.settings.get("skin") or next(iter(self.skins)))

    def build(self):
        Window.clearcolor = (0.97, 0.94, 0.90, 1)
        if self.skin_id not in self.skins:
            self.skin_id = next(iter(self.skins))
        return CatRoot(self.skins, self.skin_id)

    def set_skin(self, skin_id: str) -> None:
        self.skin_id = skin_id
        self.settings["skin"] = skin_id
        store.save_settings(self.user_data_dir, self.settings)

    def on_pause(self):
        return True

    def on_resume(self):
        Clock.schedule_once(lambda _dt: self.root.stage._sync(), 0)


if __name__ == "__main__":
    CatMaousApp().run()
