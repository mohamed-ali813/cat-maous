"""The Android cat's behaviour: walking, sitting, napping and being petted.

Coordinates are screen pixels with the origin at the top left; ``pos`` is where
the cat's paws are.  This module owns no UI code at all, which keeps it
testable without Kivy (see ``tests/test_world.py``).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # imported for typing only; keeps Kivy out of this module
    from .sprite import Pose


@dataclass
class CatWorld:
    width: float
    height: float
    size: float = 120.0
    rng: random.Random = field(default_factory=random.Random)

    def __post_init__(self) -> None:
        if not hasattr(self, "rng") or self.rng is None:
            self.rng = random.Random()
        self.pos = [self.width * 0.5, self.height * 0.72]
        self.vel = [0.0, 0.0]
        self.facing = 1
        self.state = "sit"
        self.target: list[float] | None = None
        self.idle = 0.0
        self.pause = 1.2
        self.phase = 0.0
        self.happy_until = 0.0
        self.startle_until = 0.0
        self.blink_until = 0.0
        self.next_blink = 3.0
        self.time = 0.0
        self.sleep_started = 0.0
        self.nap = 30.0
        self.pointer: list[float] | None = None
        self.pointer_time = -10.0

    # ------------------------------------------------------------------ input
    def resize(self, width: float, height: float) -> None:
        self.width = max(80.0, width)
        self.height = max(80.0, height)
        self.pos[0] = min(max(self.x_margin, self.pos[0]), self.width - self.x_margin)
        self.pos[1] = min(max(self.top_margin, self.pos[1]), self.height - 4)

    @property
    def x_margin(self) -> float:
        return self.size * 0.62

    @property
    def top_margin(self) -> float:
        return self.size * 1.10

    def walk_speed(self) -> float:
        return max(60.0, self.size * 0.75)

    def run_speed(self) -> float:
        return self.walk_speed() * 2.4

    def touch(self, x: float, y: float) -> None:
        """A finger landed on the screen: the cat comes over to it."""
        self.pointer = [x, y]
        self.pointer_time = self.time
        self.target = [
            min(max(self.x_margin, x), self.width - self.x_margin),
            min(max(self.top_margin, y), self.height - 4),
        ]
        self.state = "walk"
        self.pause = 0.0
        self.idle = 0.0

    def pet(self) -> None:
        """The cat itself was tapped: a happy, purring reaction."""
        self.happy_until = self.time + 1.6
        self.state = "sit"
        self.target = None
        self.vel = [0.0, 0.0]
        self.pause = max(self.pause, 1.0)
        self.idle = 0.0

    def wake(self) -> None:
        self.startle_until = self.time + 1.1
        self.state = "sit"
        self.pause = max(self.pause, 0.8)
        self.idle = 0.0

    # ----------------------------------------------------------------- update
    def update(self, dt: float) -> None:
        dt = max(0.0, min(0.1, dt))
        self.time += dt
        self.idle += dt

        if self.time >= self.next_blink:
            self.blink_until = self.time + 0.16
            self.next_blink = self.time + self.rng.uniform(2.2, 6.4)

        if self.state == "sleep":
            self.vel = [0.0, 0.0]
            self._maybe_wake()
            return


        if self.pause > 0.0:
            self.pause -= dt
            self.vel = [0.0, 0.0]
            if self.pause <= 0.0 and self.target is None:
                self._choose_target()
            if self.idle > 18.0 and self.rng.random() < dt * 0.4:
                self._fall_asleep()
            self._animate(dt, moving=False)
            return

        if self.target is None:
            self._choose_target()

        if self.target is not None:
            dx = self.target[0] - self.pos[0]
            dy = self.target[1] - self.pos[1]
            distance = math.hypot(dx, dy)
            if distance < 8.0:
                self.pos[0], self.pos[1] = self.target
                self.target = None
                self.state = "sit"
                self.pause = self.rng.uniform(1.4, 4.2)
                self.vel = [0.0, 0.0]
            else:
                speed = self.run_speed() if distance > self.size * 3.0 else self.walk_speed()
                self.vel[0] = dx / distance * speed
                self.vel[1] = dy / distance * speed
                if abs(self.vel[0]) > 12.0:
                    self.facing = 1 if self.vel[0] > 0 else -1
                self.state = "run" if distance > self.size * 3.0 else "walk"
                self.pos[0] += self.vel[0] * dt
                self.pos[1] += self.vel[1] * dt
                self.pos[0] = min(max(self.x_margin, self.pos[0]), self.width - self.x_margin)
                self.pos[1] = min(max(self.top_margin, self.pos[1]), self.height - 4)
                self._animate(dt, moving=True)
                return

        self._animate(dt, moving=False)
        if self.idle > 18.0 and self.rng.random() < dt * 0.4:
            self._fall_asleep()

    def _fall_asleep(self) -> None:
        self.state = "sleep"
        self.sleep_started = self.time
        self.nap = self.rng.uniform(25.0, 60.0)
        self.vel = [0.0, 0.0]
        self.target = None

    def _maybe_wake(self) -> None:
        # A finger near the cat, or the end of the nap, wakes it up.
        if self.pointer is not None and self.time - self.pointer_time < 0.4:
            self.state = "sit"
            self.idle = 0.0
            self.pause = 1.0
            return
        if self.time - self.sleep_started > self.nap:
            self.state = "sit"
            self.pause = self.rng.uniform(0.8, 2.0)

    def _choose_target(self) -> None:
        span_x = max(20.0, self.width - self.x_margin * 2)
        span_y = max(20.0, self.height - self.top_margin - 20)
        self.target = [
            self.x_margin + self.rng.random() * span_x,
            self.top_margin + self.rng.random() ** 0.7 * span_y,
        ]
        self.state = "walk"

    def _animate(self, dt: float, moving: bool) -> None:
        speed = math.hypot(self.vel[0], self.vel[1])
        if moving:
            stride = max(14.0, self.size * 0.30)
            self.phase += math.tau * min(3.4, max(0.45, speed / stride)) * dt
        else:
            self.phase += dt * 1.2

    # -------------------------------------------------------------------- pose
    @property
    def pose(self) -> "Pose":
        from .sprite import Pose

        moving = self.state in ("walk", "run") and math.hypot(*self.vel) > 6.0
        leg_frame = int(self.phase / (math.pi / 2)) % 4 if moving else 0
        bob = 1 if (leg_frame in (1, 3) if moving else int(self.time / 1.15) % 2) else 0
        sway = (1 if leg_frame in (0, 1) else -1) if moving else int(round(math.sin(self.time) * 1.2))
        look_x = 0
        look_y = 0
        if self.pointer is not None and self.state != "sleep":
            dx = self.pointer[0] - self.pos[0]
            if abs(dx) > 12:
                look_x = max(-1, min(1, int(round(dx / max(60.0, self.size)))))
        return Pose(
            time=self.time,
            facing=self.facing,
            walking=moving,
            leg_frame=leg_frame,
            bob=bob,
            sway=sway,
            blink=self.time < self.blink_until,
            look_x=look_x * self.facing,
            look_y=look_y,
            sleep=self.state == "sleep",
            happy=self.time < self.happy_until,
            startled=self.time < self.startle_until,
        )
