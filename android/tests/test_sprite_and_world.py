"""Headless checks for the Android build (no Kivy needed).

Run with:  python3 android/tests/test_sprite_and_world.py
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from catmaous_android import store  # noqa: E402
from catmaous_android.sprite import Pose, SpriteCat  # noqa: E402
from catmaous_android.world import CatWorld  # noqa: E402

ROWS = 30


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_skins() -> None:
    skins = store.load_skins()
    check(len(skins) >= 5, f"expected the shared skins, found {sorted(skins)}")
    check(all("body" in skin for skin in skins.values()), "every skin needs a body colour")
    print(f"  skins: {len(skins)} ({', '.join(skins)})")


def test_rects() -> None:
    skins = store.load_skins()
    poses = {
        "sit": Pose(),
        "walk": Pose(walking=True, leg_frame=1, bob=1, sway=1),
        "sleep": Pose(sleep=True, time=1.5),
        "happy": Pose(happy=True),
        "left": Pose(facing=-1),
    }
    for skin_id, skin in skins.items():
        cat = SpriteCat(skin, rows=ROWS)
        for name, pose in poses.items():
            rects = cat.rects(pose)
            check(bool(rects), f"{skin_id}/{name} drew nothing")
            for x, y, w, color in rects:
                check(0 <= x < ROWS and 0 <= y < ROWS, f"{skin_id}/{name}: rect off-grid at {x},{y}")
                check(x + w <= ROWS, f"{skin_id}/{name}: rect crosses the right edge")
                check(len(color) == 3 and all(0 <= channel <= 255 for channel in color),
                      f"{skin_id}/{name}: bad colour {color}")
        # The cat must actually be mirrored when it turns around.
        right = cat.rects(Pose())
        left = cat.rects(Pose(facing=-1))
        check(right != left, f"{skin_id}: facing -1 is not mirrored")
    print(f"  sprites: {len(skins)} skins x {len(poses)} poses ok")


def test_world() -> None:
    world = CatWorld(720, 1280, size=240)
    start = tuple(world.pos)
    for _ in range(120):
        world.update(1 / 30)
    check(tuple(world.pos) != start or world.state != "sit", "the cat never moved")
    world.touch(60, 200)
    for _ in range(1200):
        world.update(1 / 30)
        check(world.x_margin - 1 <= world.pos[0] <= world.width - world.x_margin + 1,
              f"cat left the screen horizontally: {world.pos}")
        check(world.top_margin - 1 <= world.pos[1] <= world.height + 1,
              f"cat left the screen vertically: {world.pos}")
    check(world.state == "sleep", f"an idle cat should fall asleep, state={world.state}")
    world.pet()
    check(world.pose.happy, "petting should make the cat happy")
    world.update(2.0)  # a long frame must not explode the simulation
    print(f"  world: state={world.state} pos=({world.pos[0]:.0f}, {world.pos[1]:.0f})")


def test_settings_roundtrip(tmp: str) -> None:
    store.save_settings(tmp, {"skin": "miso"})
    check(store.load_settings(tmp).get("skin") == "miso", "settings did not round-trip")
    print("  settings: saved and reloaded")


def main() -> None:
    import tempfile

    print("android checks")
    test_skins()
    test_rects()
    test_world()
    with tempfile.TemporaryDirectory() as tmp:
        test_settings_roundtrip(tmp)
    print("all android checks passed")


if __name__ == "__main__":
    main()
