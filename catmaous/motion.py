"""The cat's little brain: states, wandering, chasing and sleeping."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PyQt6.QtCore import QPointF

from .config import Config
from .layout import Layout, clamp_to_rect

Point = QPointF


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a.x() - b.x(), a.y() - b.y())


def _approach(current: float, target: float, rate: float, dt: float) -> float:
    return current + (target - current) * (1.0 - math.exp(-rate * dt))


@dataclass
class Pose:
    time: float = 0.0
    state: str = "sit"
    facing: int = 1
    walk_phase: float = 0.0
    speed: float = 0.0
    walk_amp: float = 0.0
    bob: float = 0.0
    lean: float = 0.0
    blink: float = 0.0
    look_x: float = 0.0
    look_y: float = 0.0
    sit: float = 0.0
    sleep: float = 0.0
    head_tilt: float = 0.0
    tail_phase: float = 0.0
    ear_twitch: float = 0.0
    yaw: float = 0.0
    meow: float = 0.0
    # Reactions: how much the cat is enjoying being petted, how startled it
    # is, how playful, and which expression its face should wear.
    purr: float = 0.0
    startle: float = 0.0
    play: float = 0.0
    pounce: float = 0.0
    bat_phase: float = 0.0
    swat: float = 0.0
    turn: float = 0.0
    breathe: float = 0.0
    expr: str = "neutral"
    expr_amt: float = 0.0


@dataclass
class YarnBall:
    """A ball of wool the cat can chase and bat around."""

    pos: Point
    vel: Point
    radius: float
    spin: float = 0.0
    life: float = 0.0
    last_hit: float = -10.0
    floor_y: float = 0.0


class CatBrain:
    """Anchors the cat's feet in global (virtual desktop) coordinates."""

    def __init__(self, layout: Layout, cfg: Config, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.cfg = cfg
        self.layout = layout
        self.pos = self._starting_position(layout)
        self.vel = Point(0, 0)
        self.facing = 1
        self.state = "sit"
        self._target: Point | None = None
        self._chasing = False
        self._pause_until = 0.0
        self._idle_since = 0.0
        self._zoomie_until = 0.0
        self._nap_until = 0.0
        self._sleep_started = 0.0
        self._sleep_cursor: Point | None = None
        self._last_cursor: Point | None = None
        self._last_cursor_move = -1000.0
        self._cursor_speed = 0.0
        self._next_blink = self.rng.uniform(2.0, 5.5)
        self._blink_start: float | None = None
        self._next_ear = self.rng.uniform(2.0, 7.0)
        self._ear_start: float | None = None
        self._ear_amount = 0.0
        self._walk_phase = 0.0
        self._yaw = 0.0
        self._crossing = False
        self._sit = 1.0
        self._sleep = 0.0
        self._pose = Pose()
        self._now = 0.0
        # Voice and mischief.  ``_effects`` carries one-shot requests ("meow",
        # "close_window", …) up to the application, which owns the desktop.
        self._meow_start = -10.0
        self._meow_until = -10.0
        self._meow_loud = False
        self._next_meow = 0.0
        self._effects: list[str] = []
        self._next_mischief = 0.0
        self._next_desktop = 0.0
        self._stare_until = 0.0
        # Reactions and play.
        self._purr = 0.0
        self._pet_charge = 0.0
        self._purr_emit = 0.0
        self._startle = 0.0
        self._startle_at = -100.0
        self._happy_until = 0.0
        self._play = 0.0
        self._bat = 0.0
        self._bat_phase = 0.0
        self._swat = 0.0
        self._pounce = 0.0
        self._turn = 0.0
        self._expr = "neutral"
        self._expr_amt = 0.0
        self.ball: YarnBall | None = None
        self._ball_cooldown = 0.0

    # ------------------------------------------------------------------ setup
    @staticmethod
    def _starting_position(layout: Layout) -> Point:
        screen = max(layout.screens, key=lambda item: item.rect.width() * item.rect.height())
        return Point(
            screen.rect.center().x(),
            screen.rect.top() + screen.rect.height() * 0.72,
        )

    def set_layout(self, layout: Layout) -> None:
        self.layout = layout
        self.pos = layout.clamp(
            self.pos,
            self._x_margin(layout),
            self._top_margin(),
            8,
        )
        if self._target is not None:
            self._target = layout.clamp(
                self._target,
                self._x_margin(layout),
                self._top_margin(),
                8,
            )

    # ------------------------------------------------------------------ units
    def _compensation(self) -> float:
        try:
            return self.layout.compensation(self.pos)
        except Exception:  # noqa: BLE001 - layout might be empty during start-up
            return 1.0

    def _x_margin(self, layout: Layout | None = None) -> float:
        return self.cfg.size * 0.62 * self._compensation()

    def _top_margin(self) -> float:
        return self.cfg.size * 1.10 * self._compensation()

    def _bottom_margin(self) -> float:
        return 7.0

    @property
    def speed_walk(self) -> float:
        scale = math.sqrt(max(0.6, self.cfg.size / 120.0))
        return 84.0 * self.cfg.speed * scale

    @property
    def speed_run(self) -> float:
        scale = math.sqrt(max(0.6, self.cfg.size / 120.0))
        return 320.0 * self.cfg.speed * scale

    @property
    def chase_speed(self) -> float:
        """Fast enough to catch a rolling ball even on a calm speed setting."""
        return max(self.speed_run * 1.6, 155.0 * self._compensation())

    # --------------------------------------------------------------- lifecycle
    def _cursor_recent(self, now: float, seconds: float) -> bool:
        return now - self._last_cursor_move <= seconds

    def _start_sleep(self, now: float, cursor: Point | None) -> None:
        self.state = "sleep"
        self._sleep_started = now
        self._sleep_cursor = Point(cursor) if cursor is not None else None
        self._nap_until = now + self.rng.uniform(20.0, 65.0)
        self._target = None
        self._chasing = False
        self.vel = Point(0, 0)
        self._idle_since = now

    def _wake(self, now: float) -> None:
        if self.state != "sleep":
            return
        self.state = "sit"
        self._sleep = 0.0
        self._pause_until = now + self.rng.uniform(0.8, 1.8)
        self._idle_since = now
        self._sleep_cursor = None
        self._chasing = False
        if now >= self._next_meow and self.rng.random() < 0.4:
            self._start_meow(now, loud=False)

    # ------------------------------------------------------------- reactions
    def _start_meow(self, now: float, loud: bool) -> None:
        self._meow_start = now
        self._meow_until = now + (1.15 if loud else 0.74)
        self._meow_loud = loud
        self._next_meow = now + self.rng.uniform(10.0, 30.0)
        self._effects.append("meow_loud" if loud else "meow")

    def take_effects(self) -> list[str]:
        """Return (and clear) the one-shot requests produced since the last call."""
        effects, self._effects = self._effects, []
        return effects

    # ---------------------------------------------------------------- touches
    def _head_point(self, cfg: Config) -> Point:
        return Point(self.pos.x(), self.pos.y() - cfg.size * 0.62)

    def _react(self, expr: str, seconds: float, now: float) -> None:
        self._expr = expr
        self._expr_amt = 1.0
        self._happy_until = now + seconds

    def press(self, now: float) -> None:
        """The cat was clicked / pressed on."""
        if self.state == "sleep":
            # Wake up with a jolt.
            self.state = "sit"
            self._sleep = 0.0
            self._startle = 1.0
            self._startle_at = now
            self._react("startled", 1.9, now)
            self._effects.append("startle")
            self._pause_until = now + 1.8
            self._idle_since = now
            self._sleep_cursor = None
            self._chasing = False
            self._target = None
            self.vel = Point(0, 0)
            return

        # Awake: a happy little greeting that invites more petting.
        self._pet_charge = max(self._pet_charge, 0.9)
        self._react("happy", 1.7, now)
        self._pause_until = max(self._pause_until, now + 1.2)
        if now >= self._next_meow:
            self._start_meow(now, loud=False)

    def toss_ball(self, now: float) -> None:
        """Drop a ball of wool next to the cat and let it play."""
        size = self.cfg.size
        radius = max(7.0, size * 0.19)
        start = Point(self.pos.x() + self.facing * size * 0.8, self.pos.y() - size * 0.9)
        self.ball = YarnBall(
            pos=self.layout.clamp(start, radius, size * 0.4, 2.0),
            vel=Point(self.facing * 210.0, -210.0),
            radius=radius,
            floor_y=self.pos.y(),
        )
        self._ball_cooldown = now + 1.0
        self._react("happy", 1.2, now)

    def take_ball(self) -> None:
        self.ball = None

    # ------------------------------------------------------------------- play
    def _update_ball(self, dt: float, now: float) -> None:
        ball = self.ball
        if ball is None:
            return
        ball.life += dt
        if ball.life > 180.0:
            self.ball = None
            return
        screen = self.layout.screen_at(ball.pos)
        # The floor is the line the cat walks on, so the ball always comes back
        # within paw's reach instead of dropping to the bottom of the screen.
        ground = ball.floor_y - ball.radius
        ball.vel.setY(ball.vel.y() + 2100.0 * dt)
        ball.pos = Point(ball.pos.x() + ball.vel.x() * dt, ball.pos.y() + ball.vel.y() * dt)
        ball.spin += ball.vel.x() * dt * 0.05

        if ball.pos.y() > ground:
            ball.pos.setY(ground)
            if abs(ball.vel.y()) > 45.0:
                ball.vel.setY(-ball.vel.y() * 0.42)
            else:
                ball.vel.setY(0.0)
            ball.vel.setX(ball.vel.x() * (0.88 if abs(ball.vel.x()) < 500 else 0.75))
            if abs(ball.vel.x()) < 8.0:
                ball.vel.setX(0.0)

        left = screen.rect.left() + ball.radius + 3.0
        right = screen.rect.right() - ball.radius - 3.0
        if ball.pos.x() < left:
            ball.pos.setX(left)
            ball.vel.setX(abs(ball.vel.x()) * 0.62)
        elif ball.pos.x() > right:
            ball.pos.setX(right)
            ball.vel.setX(-abs(ball.vel.x()) * 0.62)

        # The cat bats it away whenever it gets a paw on it.
        reach = self.cfg.size * 0.72
        if now > self._ball_cooldown and _distance(ball.pos, self.pos) < reach:
            dx = ball.pos.x() - self.pos.x()
            dy = ball.pos.y() - (self.pos.y() - self.cfg.size * 0.2)
            length = math.hypot(dx, dy) or 1.0
            power = min(470.0, 300.0 + self.rng.uniform(0.0, 220.0))
            ball.vel = Point(dx / length * power, -self.rng.uniform(110.0, 260.0))
            ball.last_hit = now
            self._ball_cooldown = now + 0.55
            self._pause_until = max(self._pause_until, now + 0.3)
            self._bat = 1.0
            self._pounce = 1.0
            self._react("happy", 1.1, now)
            if self.rng.random() < 0.35 and now >= self._next_meow:
                self._start_meow(now, loud=False)

    def _update_play(self, dt: float, now: float, cfg: Config, cursor: Point | None) -> None:
        """Crouching and swatting: at the ball, or at a pointer waved nearby."""
        ball = self.ball
        score = 0.0
        if ball is not None and self.state != "sleep":
            score = 1.0
        elif (
            cfg.play
            and cursor is not None
            and self.state != "sleep"
            and self._purr < 0.35
        ):
            head = self._head_point(cfg)
            if _distance(cursor, head) < cfg.size * 3.0 and self._cursor_speed > 320.0:
                score = 0.9
        self._play = _approach(self._play, score, 5.0 if score else 2.2, dt)
        self._pounce = _approach(self._pounce, 0.0, 2.6, dt)
        self._bat = _approach(self._bat, 0.0, 3.0, dt)
        # Paws only reach for the toy once the cat is actually on top of it;
        # while it is still running over, the legs just walk.
        with_ball = ball is not None and abs(ball.pos.x() - self.pos.x()) <= cfg.size * 0.95
        with_pointer = ball is None and score > 0.0 and cursor is not None
        self._swat = _approach(self._swat, 1.0 if (with_ball or with_pointer) else 0.0, 8.0, dt)
        if self._play < 0.35:
            return

        if self._swat > 0.15:
            self._bat_phase += math.tau * (1.6 + 1.4 * self._play) * dt
        if ball is not None:
            # Chase it down wherever it went, and swat it again on arrival.
            dx = ball.pos.x() - self.pos.x()
            dist = abs(dx)
            if dist > 6.0:
                self.facing = 1 if dx > 0 else -1
            reach = cfg.size * 0.55
            if dist > reach:
                running = dist > cfg.size * 2.2
                speed = self.chase_speed if running else self.speed_walk * 1.5
                self.vel = Point(self.facing * speed, 0.0)
                dy = (ball.floor_y - ball.radius) - self.pos.y()
                if abs(dy) > 6.0:
                    self.vel.setY(max(-speed * 0.7, min(speed * 0.7, dy * 4.0)))
                self.state = "run" if running else "walk"
                if dist < cfg.size * 1.4 and self.rng.random() < dt * 3.0:
                    self._pounce = 1.0
            else:
                self.vel = Point(0, 0)
                self.state = "sit"
                self._pause_until = max(self._pause_until, now + 0.3)
            return

        self.state = "sit"
        self._pause_until = max(self._pause_until, now + 0.6)
        self.vel = Point(0, 0)
        if cursor is not None:
            dx = cursor.x() - self.pos.x()
            if abs(dx) > 12.0:
                self.facing = 1 if dx > 0 else -1

    # --------------------------------------------------------------- mischief
    def _update_mischief(self, now: float, cfg: Config, cursor: Point | None) -> None:
        """Something unexpected every so often, but only while sitting still."""
        if not cfg.mischief:
            self._next_mischief = now + 6.0
            return
        if self._purr > 0.3 or self._play > 0.4 or self.ball is not None or self._startle > 0.3:
            # Enjoying a cuddle or a game: no pranks now.
            self._next_mischief = now + 12.0
            return
        if self._next_mischief <= 0.0:
            # Grace period after the cat starts: no surprises while you are
            # still looking at your fresh desktop.
            self._next_mischief = now + self.rng.uniform(20.0, 45.0)
            self._next_desktop = now + self.rng.uniform(90.0, 180.0)
            return
        if now < self._next_mischief:
            return
        if self.state not in ("sit", "sleep") or self._target is not None:
            self._next_mischief = now + 3.0
            return
        if self.state == "sleep":
            # Napping cats wake up to do something silly too.
            self._wake(now)

        # Touching your windows is rationed separately, so the cat can be
        # lively without becoming a menace.
        desktop_ready = now >= self._next_desktop
        options = [
            ("meow", 34),
            ("scream", 12),
            ("approach", 22),
            ("zoomies", 18),
            ("close_window", 8 if desktop_ready else 0),
            ("open_app", 8 if desktop_ready else 0),
        ]
        total = sum(weight for _, weight in options)
        pick = self.rng.uniform(0.0, total)
        choice = options[-1][0]
        for name, weight in options:
            pick -= weight
            if pick <= 0.0:
                choice = name
                break

        if choice == "meow":
            self._start_meow(now, loud=False)
            self._pause_until = now + 1.1
        elif choice == "scream":
            self._start_meow(now, loud=True)
            self._pause_until = now + 1.7
        elif choice == "approach" and cursor is not None:
            # Walk right up to the pointer and stare at it.
            offset = cfg.size * self.rng.uniform(0.5, 0.9)
            side = self.rng.choice((-1.0, 1.0))
            target = Point(cursor.x() + side * offset, cursor.y() + offset * 0.35)
            self._target = self.layout.clamp(target, self._x_margin(), self._top_margin(), self._bottom_margin())
            self._chasing = True
            self.state = "walk"
            self._pause_until = now
            self._stare_until = now + 9.0
        elif choice == "zoomies":
            self._choose_target(now)
            self._zoomie_until = now + self.rng.uniform(1.6, 2.8)
            self._pause_until = now
        elif choice == "close_window":
            self._effects.append("close_window")
            self._pause_until = now + 2.2
            self._start_meow(now + 0.9, loud=False)
            self._next_desktop = now + self.rng.uniform(200.0, 480.0)
        elif choice == "open_app":
            self._effects.append("open_app")
            self._pause_until = now + 2.0
            self._start_meow(now + 0.7, loud=False)
            self._next_desktop = now + self.rng.uniform(200.0, 480.0)
        else:
            self._start_meow(now, loud=False)
            self._pause_until = now + 1.0

        calm = 1.25 - 0.55 * cfg.randomness
        self._next_mischief = now + self.rng.uniform(28.0, 78.0) * max(0.45, calm)

    # ------------------------------------------------------------ screen hops
    def _bridge_point(self, origin, target) -> Point | None:
        """A step that lines the cat up with another output before crossing.

        Outputs often differ in height, so walking straight at the neighbour's
        lower area would drag the cat through a strip that belongs to neither
        screen.  The neighbour's own inner area is used as the landing point,
        reached at a height both screens cover.
        """
        x_margin = self._x_margin()
        top = self._top_margin()
        bottom = self._bottom_margin()

        if origin.left() <= target.right() and target.left() <= origin.right():
            low = max(origin.top(), target.top()) + top
            high = min(origin.bottom(), target.bottom()) - bottom
            if high > low:
                y = max(low, min(high, self.pos.y()))
                if target.center().x() >= origin.center().x():
                    near = origin.right() - x_margin * 0.5
                    far = target.left() + x_margin * 0.5
                else:
                    near = origin.left() + x_margin * 0.5
                    far = target.right() - x_margin * 0.5
                if low <= self.pos.y() <= high:
                    return Point(far, y)
                return Point(near, y)

        if origin.top() <= target.bottom() and target.top() <= origin.bottom():
            low = max(origin.left(), target.left()) + x_margin
            high = min(origin.right(), target.right()) - x_margin
            if high > low:
                x = max(low, min(high, self.pos.x()))
                if target.center().y() >= origin.center().y():
                    near = origin.bottom() - 8.0
                    far = target.top() + top * 0.6
                else:
                    near = origin.top() + 8.0
                    far = target.bottom() - bottom - 6.0
                if low <= self.pos.x() <= high:
                    return Point(x, far)
                return Point(x, near)

        return None

    def _route(self, target: Point) -> Point:
        """The point to walk at right now (a bridge, or the target itself)."""
        self._crossing = False
        if not self.cfg.cross_screen:
            return target
        origin = self.layout.screen_at(self.pos)
        destination = self.layout.screen_at(target)
        if origin is destination:
            return target
        self._crossing = True
        bridge = self._bridge_point(origin.rect, destination.rect)
        return bridge if bridge is not None else target

    def _choose_target(self, now: float) -> None:
        target = self.layout.random_point(
            self.rng,
            self._x_margin(),
            self._top_margin(),
            self._bottom_margin(),
            current=self.pos,
            allow_other_screens=self.cfg.cross_screen,
        )
        # Do not pick a spot right under our paws.
        for _ in range(6):
            if _distance(target, self.pos) >= max(160.0, self.cfg.size * 1.5):
                break
            target = self.layout.random_point(
                self.rng,
                self._x_margin(),
                self._top_margin(),
                self._bottom_margin(),
                current=self.pos,
                allow_other_screens=self.cfg.cross_screen,
            )
        self._target = target
        self._chasing = True
        self._zoomie_until = 0.0
        self.state = "walk"
        self._idle_since = now
        if self.rng.random() < 0.10 + 0.20 * self.cfg.randomness:
            self._zoomie_until = now + self.rng.uniform(0.8, 2.2)

    def _arrive(self, now: float) -> None:
        self.state = "sit"
        self._target = None
        self._chasing = False
        self.vel = Point(0, 0)
        calm = 1.25 - 0.55 * self.cfg.randomness
        self._pause_until = now + self.rng.uniform(1.4, 4.8) * max(0.5, calm)
        self._idle_since = now
        if now < self._stare_until:
            # Just walked up to the pointer on purpose: sit and stare.
            self._pause_until = now + 4.0
        elif now >= self._next_meow and self.rng.random() < 0.30:
            self._start_meow(now + 0.2, loud=False)

    # ------------------------------------------------------------------ update
    def update(
        self,
        dt: float,
        now: float,
        cursor: Point | None,
        layout: Layout,
        cfg: Config,
    ) -> None:
        dt = max(0.0, min(0.09, dt))
        self._now = now
        self.cfg = cfg
        if layout is not self.layout:
            self.layout = layout
            self.pos = layout.clamp(self.pos, self._x_margin(layout), self._top_margin(), self._bottom_margin())

        if cursor is not None:
            if self._last_cursor is None:
                self._last_cursor = Point(cursor)
                self._last_cursor_move = now
            else:
                moved = _distance(cursor, self._last_cursor)
                if moved > 2.0:
                    instant_speed = moved / max(dt, 0.001)
                    self._cursor_speed = _approach(self._cursor_speed, instant_speed, 8.0, dt)
                    self._last_cursor_move = now
                    self._last_cursor = Point(cursor)
                else:
                    self._cursor_speed = _approach(self._cursor_speed, 0.0, 4.0, dt)
        else:
            self._cursor_speed = _approach(self._cursor_speed, 0.0, 4.0, dt)

        self._update_blink(now)
        self._update_ear(now)
        self._update_startle(dt)
        self._update_petting(now, cursor, cfg, dt)
        self._update_ball(dt, now)
        self._update_play(dt, now, cfg, cursor)
        self._update_mischief(now, cfg, cursor)
        self._crossing = False

        if self.state == "sleep":
            self._update_sleep(now, cursor)
        elif self.ball is not None and self._play > 0.25 and self._purr < 0.4:
            # Chasing the ball: _update_play has already steered us at it.
            pass
        elif self._purr > 0.35 or self._play > 0.5:
            # Being petted or playing: stay put and enjoy it.
            self.state = "sit"
            self._decelerate(dt, 9.0)
        else:
            follow = cfg.mode == "follow" or (
                cfg.mode == "mix" and cursor is not None and self._cursor_recent(now, 4.0)
            )
            if follow and cursor is not None:
                self._update_follow(dt, now, cursor, cfg)
            else:
                self._update_wander(dt, now, cfg)

        self._integrate(dt)
        self._update_pose(now, cursor, cfg, dt)

    # -------------------------------------------------------------- reactions
    def _update_startle(self, dt: float) -> None:
        # Decays over roughly a second and a half, independent of frame rate.
        self._startle = _approach(self._startle, 0.0, 2.2, dt)

    def _update_petting(self, now: float, cursor: Point | None, cfg: Config, dt: float) -> None:
        """A pointer resting on the cat and moving gently is a hand petting it."""
        petting = False
        if cursor is not None:
            head = self._head_point(cfg)
            near = _distance(cursor, head) < cfg.size * 0.95
            # Gently: a slow stroke, not a flick. Fast movement is play.
            moving = now - self._last_cursor_move < 0.35 and 4.0 < self._cursor_speed < 320.0
            petting = near and moving

        self._pet_charge = max(
            0.0,
            min(1.4, self._pet_charge + (dt * 1.1 if petting else -dt * 0.55)),
        )
        wants = self._pet_charge > 0.45 and self.state != "sleep"
        if petting and self.state == "sleep":
            # A gentle hand wakes a sleeping cat without scaring it.
            self._wake(now)
            self._react("sleepy", 1.0, now)
            wants = True
        self._purr = _approach(self._purr, 1.0 if wants else 0.0, 3.4 if wants else 1.6, dt)

        if self._purr > 0.4:
            if now >= self._purr_emit:
                self._purr_emit = now + 2.6
                self._effects.append("purr")
            self._pause_until = max(self._pause_until, now + 0.9)
            self._target = None
            self._chasing = False
            self._idle_since = now

    # ------------------------------------------------------------------- sleep
    def _update_sleep(self, now: float, cursor: Point | None) -> None:
        if cursor is not None and self._sleep_cursor is not None:
            if _distance(cursor, self._sleep_cursor) > 32.0:
                self._wake(now)
                return
        if now >= self._nap_until:
            self._wake(now)
            return
        self.vel = Point(0, 0)

    # ------------------------------------------------------------------ follow
    def _update_follow(self, dt: float, now: float, cursor: Point, cfg: Config) -> None:
        screen = self.layout.screen_at(cursor)
        if not cfg.cross_screen:
            screen = self.layout.screen_at(self.pos)
        target = self.layout.clamp(cursor, self._x_margin(), self._top_margin(), self._bottom_margin())
        if not cfg.cross_screen:
            target = clamp_to_rect(cursor, screen.rect, self._x_margin(), self._top_margin(), self._bottom_margin())

        dist = _distance(target, self.pos)
        if not self._chasing:
            if dist > cfg.follow_distance + 34:
                self._chasing = True
                self._idle_since = now
        else:
            if dist <= cfg.follow_distance:
                self._chasing = False
                self._target = None
                self.state = "sit"
                self._idle_since = now
                self._pause_until = now + 0.4
                self._decelerate(dt, 14.0)
                return

        if not self._chasing:
            self.state = "sit"
            self._decelerate(dt, 12.0)
            if now - self._idle_since > cfg.sleep_after and self._cursor_speed < 30.0:
                self._start_sleep(now, cursor)
            return

        self._target = target
        running = (
            dist > 430.0 * max(0.6, cfg.speed)
            or self._cursor_speed > 900.0
            or dist > cfg.follow_distance * 5.0
        )
        self.state = "run" if running else "walk"
        self._move_towards(self._route(target), self.speed_run if running else self.speed_walk, dt)
        self._idle_since = now

    # ------------------------------------------------------------------ wander
    def _update_wander(self, dt: float, now: float, cfg: Config) -> None:
        if self._target is None:
            if now < self._pause_until:
                self.state = "sit"
                self._decelerate(dt, 10.0)
                if now - self._idle_since > cfg.sleep_after and self._cursor_speed < 20.0:
                    self._start_sleep(now, None)
                return

            screen = self.layout.screen_at(self.pos)
            if (
                now - self._idle_since > cfg.sleep_after
                and self._cursor_speed < 20.0
                and self.rng.random() < 0.55
            ) or self.rng.random() < 0.10:
                self._start_sleep(now, None)
                return
            self._choose_target(now)
            screen = self.layout.screen_at(self._target) if self._target is not None else screen

        if self._target is None:
            return

        dist = _distance(self._target, self.pos)
        if dist < 11.0:
            self._arrive(now)
            return

        # Occasional zoomies and detours, controlled by the randomness slider.
        if self._zoomie_until <= now and self.rng.random() < cfg.randomness * 0.045 * dt * 60.0:
            if self.rng.random() < 0.35:
                self._choose_target(now)
            else:
                self._zoomie_until = now + self.rng.uniform(0.7, 1.8)
        if self._zoomie_until <= now and self.rng.random() < cfg.randomness * 0.02 * dt * 60.0:
            self._choose_target(now)

        running = now < self._zoomie_until
        self.state = "run" if running else "walk"
        self._move_towards(
            self._route(self._target), self.speed_run if running else self.speed_walk, dt
        )

    # ------------------------------------------------------------------- motor
    def _move_towards(self, target: Point, max_speed: float, dt: float) -> None:
        dx = target.x() - self.pos.x()
        dy = target.y() - self.pos.y()
        dist = math.hypot(dx, dy)
        if dist < 0.5:
            self._decelerate(dt, 10.0)
            return
        stop_radius = max(24.0, max_speed * 0.22)
        speed = max_speed * min(1.0, dist / stop_radius)
        desired = Point(dx / dist * speed, dy / dist * speed)
        self._steer(desired, dt)
        if abs(self.vel.x()) > 18.0:
            facing = 1 if self.vel.x() > 0 else -1
            if facing != self.facing:
                self._turn = 1.0
            self.facing = facing

    def _steer(self, desired: Point, dt: float, rate: float = 4.4) -> None:
        factor = 1.0 - math.exp(-rate * dt)
        self.vel = Point(
            self.vel.x() + (desired.x() - self.vel.x()) * factor,
            self.vel.y() + (desired.y() - self.vel.y()) * factor,
        )

    def _decelerate(self, dt: float, rate: float) -> None:
        factor = math.exp(-rate * dt)
        self.vel = Point(self.vel.x() * factor, self.vel.y() * factor)
        if abs(self.vel.x()) < 2.0:
            self.vel.setX(0.0)
        if abs(self.vel.y()) < 2.0:
            self.vel.setY(0.0)

    def _integrate(self, dt: float) -> None:
        self.pos = Point(self.pos.x() + self.vel.x() * dt, self.pos.y() + self.vel.y() * dt)
        if self._crossing:
            # Mid-hop the per-screen margin would stop the cat dead at the
            # shared edge, so only the whole desktop bounds it.
            self.pos = clamp_to_rect(self.pos, self.layout.virtual, 2.0, 2.0, 2.0)
        else:
            self.pos = self.layout.clamp(
                self.pos, self._x_margin(), self._top_margin(), self._bottom_margin()
            )

    # -------------------------------------------------------------------- pose
    def _update_blink(self, now: float) -> None:
        if self.state == "sleep":
            self._blink_start = None
            return
        if self._blink_start is None and now >= self._next_blink:
            self._blink_start = now
            self._next_blink = now + self.rng.uniform(2.2, 6.4)
        if self._blink_start is not None and now - self._blink_start > 0.17:
            self._blink_start = None

    def _update_ear(self, now: float) -> None:
        if self._ear_start is None and now >= self._next_ear:
            self._ear_start = now
            self._next_ear = now + self.rng.uniform(2.8, 8.5)
            self._ear_amount = self.rng.choice((-1.0, 1.0)) * self.rng.uniform(4.0, 9.0)
        if self._ear_start is not None and now - self._ear_start > 0.28:
            self._ear_start = None

    def _update_pose(self, now: float, cursor: Point | None, cfg: Config, dt: float) -> None:
        speed = math.hypot(self.vel.x(), self.vel.y())
        walk_norm = min(1.0, speed / max(self.speed_walk, 1.0))
        speed_norm = min(1.0, speed / max(self.speed_run, 1.0))

        if speed > 2.0:
            # Steps follow the ground covered, so the feet never slide along
            # at a speed that does not match the stride.
            stride = max(14.0, cfg.size * 0.30)
            rate = min(3.4, max(0.45, speed / stride))
            self._walk_phase += math.tau * rate * dt

        sit_target = 1.0 if self.state in ("sit", "sleep") else 0.0
        if self._play > 0.05:
            # A playing cat crouches instead of sitting upright.
            sit_target = sit_target * (1.0 - 0.45 * self._play)
        if self._startle > 0.05:
            sit_target *= 1.0 - self._startle
        sleep_target = 1.0 if self.state == "sleep" else 0.0
        self._sit = _approach(self._sit, sit_target, 8.0, dt)
        self._sleep = _approach(self._sleep, sleep_target, 3.2, dt)

        moving = speed > 12.0
        bob = math.sin(self._walk_phase * 2.0) * (0.4 + 2.0 * speed_norm) if moving else math.sin(now * 1.4) * 0.35 * (1.0 - self._sleep)
        if self._sleep > 0.5:
            bob = math.sin(now * 1.1) * 0.25
        if self._play > 0.15:
            # Little hops and a rear-up when pouncing at a toy.
            bob += math.sin(self._bat_phase) * 1.2 * self._play * self._swat + self._pounce * 7.0

        lean = max(-4.5, min(4.5, self.vel.x() / 95.0))
        if self.state == "run":
            lean *= 1.15
        self._turn = _approach(self._turn, 0.0, 9.0, dt)
        lean += self._turn * 2.6 * self.facing
        if self._play > 0.2:
            lean += math.sin(self._bat_phase * 0.5) * 1.6 * self._play * self._swat

        blink = 0.0
        if self._blink_start is not None:
            t = (now - self._blink_start) / 0.17
            if 0.0 <= t <= 1.0:
                blink = math.sin(math.pi * t)

        ear = 0.0
        if self._ear_start is not None:
            t = (now - self._ear_start) / 0.28
            if 0.0 <= t <= 1.0:
                ear = math.sin(math.pi * t) * self._ear_amount

        look_x = 0.0
        look_y = 0.0
        if cursor is not None and self._sleep < 0.4:
            head = Point(self.pos.x(), self.pos.y() - cfg.size * 0.72)
            dx = cursor.x() - head.x()
            dy = cursor.y() - head.y()
            length = math.hypot(dx, dy)
            if length > 0.001:
                look_x = max(-1.0, min(1.0, dx / max(cfg.size * 2.2, 1.0))) * self.facing
                look_y = max(-0.8, min(0.55, dy / max(cfg.size * 2.2, 1.0)))
        else:
            look_x = math.sin(now * 0.55) * 0.22
            look_y = math.sin(now * 0.8) * 0.10

        head_tilt = math.sin(now * 0.7) * 1.0
        if moving:
            head_tilt += math.sin(self._walk_phase) * (0.7 + 1.4 * speed_norm)
        if self._purr > 0.4:
            # Pushing its head into the hand.
            head_tilt += math.sin(now * 2.2) * 2.6 * self._purr
        if self._play > 0.4:
            head_tilt += math.sin(self._bat_phase) * 2.0 * self._play * self._swat

        # Side-on (3D) skins turn the camera with the direction of travel:
        # sideways is a clean profile, walking towards or away from the viewer
        # gives a three-quarter turn.
        yaw_target = 0.0
        if self.state in ("walk", "run") and speed > 24.0:
            vertical = abs(self.vel.y()) / speed
            if vertical > 0.5:
                amount = min(1.0, (vertical - 0.5) / 0.42)
                yaw_target = amount if self.vel.y() > 0 else -amount
        self._yaw = _approach(self._yaw, yaw_target, 5.0, dt)

        meow = 0.0
        if self._meow_start <= now < self._meow_until:
            span = max(0.01, self._meow_until - self._meow_start)
            progress = (now - self._meow_start) / span
            meow = math.sin(math.pi * max(0.0, min(1.0, progress))) ** 0.6
            if self._meow_loud:
                meow = min(1.0, meow * 1.2)

        # Face: the most recent feeling wins, with a soft cross-fade.
        expr = "neutral"
        amount = 0.0
        if self._sleep > 0.5:
            expr, amount = "sleepy", self._sleep
        if self._purr > 0.3:
            expr, amount = "purr", self._purr
        if self._play > 0.5 and self._purr < 0.4:
            expr, amount = "play", self._play
        if meow > 0.15 and expr == "neutral":
            expr, amount = "talking", min(1.0, meow * 1.6)
        if now < self._happy_until:
            expr, amount = self._expr, max(amount, min(1.0, (self._happy_until - now) * 1.6))
        if self._startle > 0.15:
            expr, amount = "startled", self._startle
        self._expr_amt = _approach(self._expr_amt, 1.0 if expr != "neutral" else 0.0, 6.0, dt)

        self._pose = Pose(
            time=now,
            state=self.state,
            facing=self.facing,
            walk_phase=self._walk_phase,
            speed=speed_norm,
            walk_amp=walk_norm,
            bob=bob,
            lean=lean,
            blink=blink,
            look_x=look_x,
            look_y=look_y,
            sit=self._sit,
            sleep=self._sleep,
            head_tilt=head_tilt,
            tail_phase=now * 1.8 + self._walk_phase * 0.35,
            ear_twitch=ear,
            yaw=self._yaw,
            meow=meow,
            purr=self._purr,
            startle=self._startle,
            play=self._play,
            swat=self._swat,
            turn=self._turn,
            pounce=self._pounce,
            bat_phase=self._bat_phase,
            breathe=math.sin(now * 1.7) * 0.012 * (1.0 - 0.6 * self._purr),
            expr=expr,
            expr_amt=self._expr_amt * amount if amount > 0.0 else 0.0,
        )

    @property
    def pose(self) -> Pose:
        return self._pose
