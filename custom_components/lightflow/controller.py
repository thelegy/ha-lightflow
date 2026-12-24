"""One monotonic timer and one serialized writer per virtual lamp."""

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from math import inf, isfinite
from typing import Any

from astral.sun import elevation  # type: ignore[import-untyped]
from homeassistant.const import STATE_ON
from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.sun import get_astral_observer
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CIRCADIAN,
    CONF_DIM_TO_WARM,
    CONF_FADE_LIMIT,
    CONF_JOIN_TIME,
    CONF_MAPPINGS,
    CONF_MEMBERS,
)
from .curves import CURVES, FIELDS, evaluate
from .engine import Color, Demand, Fade, Frame, Layout, Track, plan, resolve
from .lamp import Lamp
from .output import (
    adjust_color,
    async_send,
    available,
    can_fade,
    is_binary,
    member_color,
)

_LOGGER = logging.getLogger(__name__)

# Bound the linear approximation even when bulbs accept very long transitions.
_SOLAR_HORIZON = 300


def sun_elevation(state: State | None) -> float | None:
    value = state.attributes.get("elevation") if state and available(state) else None
    return value if isinstance(value, (int, float)) else None


def _observed_color(state: State) -> Color | None:
    if kelvin := state.attributes.get("color_temp_kelvin"):
        return int(kelvin)
    if hs := state.attributes.get("hs_color"):
        return hs[0], hs[1]
    return None


@dataclass(frozen=True)
class Target:
    brightness: int
    color: Color | None
    duration: float = 0
    retime: bool = False


class Controller:
    """Retarget hardware at decision boundaries, never on a frame tick."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: Mapping[str, Any],
        publish: Callable[[Frame, Context | None], None],
    ) -> None:
        self.hass = hass
        self.send = partial(async_send, hass)
        self.members: list[str] = config[CONF_MEMBERS]
        self.layout = Layout(self.members, config.get(CONF_MAPPINGS, {}))
        self._native_wake = inf
        self._adopted = False
        self._steady_target: tuple[float, Color | None] | None = None
        self._steady_color: Color | None = None
        self.circadian: bool = config[CONF_CIRCADIAN]
        self.dim_to_warm: bool = config.get(CONF_DIM_TO_WARM, self.circadian)
        self.curve_ids = tuple(config.get(k) for k in FIELDS)
        self.adaptive = self.circadian or self.dim_to_warm
        self.limit: float = config[CONF_FADE_LIMIT]
        self.join: float = config[CONF_JOIN_TIME]
        self.publish = publish
        self.lamp = Lamp()
        self.switch_deadline: tuple[Demand, float] | None = None
        self.frame: Frame | None = None
        self.managed = False
        self.next_wake = inf
        self.following_sun = False
        self.faults: set[str] = set()
        self.yielded: set[str] = set()
        self._sent: dict[str, tuple[int, Color | None, float]] = {}
        self._timer: asyncio.TimerHandle | None = None
        self._lock = asyncio.Lock()
        self._generation = 0
        self._closed = False
        self.pending_animation = None

    def _daylight(self, seconds: float) -> float:
        """Project from HA's last reading, which can be several fades old."""
        sun = self.hass.states.get("sun.sun")
        if sun is None or (angle := sun_elevation(sun)) is None:
            return 0.5
        observer = get_astral_observer(self.hass)
        end = dt_util.utcnow() + timedelta(seconds=seconds)
        angle += elevation(observer, end) - elevation(observer, sun.last_updated)
        return min(1.0, max(0.0, (angle + 6) / 36))

    async def async_curve_changed(self, key: str) -> None:
        if key in self.curve_ids and self.managed:
            self._steady_target = None
            await self.async_refresh()

    def _color_at(self, fade: Fade, seconds: float) -> Color:
        library = self.hass.data.get(CURVES, {})
        daylight, dimming = (
            library.get(k, {}).get("segments", []) for k in self.curve_ids
        )
        return adjust_color(
            fade.color,
            evaluate(daylight, self._daylight(seconds)) if self.circadian else 1,
            evaluate(dimming, fade.level) if self.dim_to_warm else 1,
        )

    def _visible_shift(
        self,
        start: Color | None,
        end: Color,
        brightness: tuple[int, ...],
        ready: set[str],
    ) -> bool:
        """Only schedule solar work when a lit bulb can render the change."""
        if start == end:
            return False
        for member, value in zip(self.members, brightness, strict=True):
            if value and member in ready:
                state = self.hass.states.get(member)
                if member_color(state, start) != member_color(state, end):
                    return True
        return False

    def _adopt(self) -> None:
        """Observe the existing lamp without moving any bulbs on installation."""
        levels = {}
        color = None
        any_on = False
        for member in self.members:
            state = self.hass.states.get(member)
            if state is None or not available(state):
                continue
            on = state.state == STATE_ON
            any_on |= on
            if is_binary(self.hass, member):
                continue
            levels[member] = (state.attributes.get("brightness") or 255) if on else 0
            if on and color is None and not self.adaptive:
                color = _observed_color(state)
        level = self.layout.adopt(levels) if any(levels.values()) else float(any_on)
        self._adopted = True
        self.lamp.adopt(level, color)

    def observe(self, state: State) -> None:
        """Learn a bulb's remembered color on first use and invalidate stale targets."""
        member = state.entity_id
        sent = self._sent.get(member)
        if (
            sent
            and sent[2] <= self.hass.loop.time()
            and (
                (state.state == STATE_ON) != bool(sent[0])
                or state.attributes.get("brightness") not in (None, sent[0])
            )
        ):
            self.forget(member)
        if (
            not self.adaptive
            and state.state == STATE_ON
            and self.frame
            and self.frame.color_owner is None
            and (color := _observed_color(state)) is not None
        ):
            self.lamp.remember_color(color)

    def forget(self, member: str) -> None:
        """A reconnected or externally controlled member needs a fresh target."""
        self._sent.pop(member, None)

    @callback
    def _wake(self, generation: int) -> None:
        # A simultaneous playback cue replaces the expired channel before
        # we plan the next combined target, regardless of timer ordering.
        self.hass.async_create_task(
            self._async_wake(generation),
            "Lightflow fade",
            eager_start=self.lamp.detach is None,
        )

    async def _async_wake(self, generation: int) -> None:
        if generation == self._generation:
            await self.async_refresh(timed=True)

    def _schedule(self, wake: float) -> None:
        self.next_wake = wake
        self._timer = self.hass.loop.call_at(wake, self._wake, self._generation)

    def _cancel_timer(self) -> None:
        self._generation += 1
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.next_wake = inf
        self.following_sun = False

    async def async_close(self) -> None:
        """Invalidate pending work and drain any service calls already sent."""
        self._closed = True
        self.pending_animation = None
        if self.lamp.detach:
            self.lamp.detach()
            self.lamp.detach = None
        self._cancel_timer()
        async with self._lock:
            pass

    async def async_refresh(
        self,
        context: Context | None = None,
        *,
        transition: float | None = None,
        replay: bool = False,
        timed: bool = False,
        animation_jumps: set[str] | None = None,
    ) -> None:
        """Reconcile the latest intent, discarding changes superseded while busy."""
        was_following_sun = self.following_sun
        self._cancel_timer()
        generation = self._generation
        async with self._lock:
            if self._closed or generation != self._generation:
                return
            now = self.hass.loop.time()
            if not self.managed:
                self._adopt()
            active = self.lamp.active(now)
            previous = self.frame
            faders = {m for m in self.members if can_fade(self.hass, m)}
            frame = self.frame = resolve(
                now, active if faders else self.lamp.steady(active)
            )
            self.publish(frame, context)
            blackout = any(d.source == "blackout" for d in active)
            ready = {
                m
                for m in self.members
                if (blackout or m not in self.yielded)
                and available(self.hass.states.get(m))
            }
            if not self.managed or not ready:
                return

            targets: dict[str, Target] = {}
            wake = inf
            if fading := ready & faders:
                changed = previous is None or (
                    previous.owner,
                    previous.color_owner,
                ) != (frame.owner, frame.color_owner)
                join = self.join if changed or replay else None
                color_jumps = set()
                if blackout:
                    join = 0
                elif animation_jumps is not None:
                    # A masked jump must not interrupt the other channel's fade.
                    scene = self.lamp.scene_key
                    if scene in (frame.owner, frame.color_owner):
                        join = None
                    if frame.owner == scene and "brightness" in animation_jumps:
                        join = 0
                    elif frame.color_owner == scene and "color" in animation_jumps:
                        color_jumps = {
                            m
                            for m in fading
                            if member_color(self.hass.states.get(m), frame.color)
                            is not None
                        }
                        if color_jumps == fading:
                            join = 0
                elif transition is not None:
                    join = transition
                elif context is not None and join is None and not frame.animated:
                    join = 0

                # A switch crossing, or a lease renewal during a solar fade,
                # must leave an already scheduled native segment alone.
                renewal = (
                    context is not None
                    and was_following_sun
                    and not changed
                    and not replay
                    and transition is None
                    and not frame.animated
                    and previous
                    and not previous.animated
                    and (previous.level, previous.color) == (frame.level, frame.color)
                    and self._native_wake <= frame.wake
                )
                if now < self._native_wake and (timed or renewal):
                    self.following_sun = was_following_sun
                else:
                    # Preserve in-flight dimmer commands across color deadlines.
                    # Color bulbs can rejoin at the original brightness deadline.
                    continuing = {}
                    if (
                        join is None
                        and (timed or animation_jumps is not None)
                        and previous
                        and frame.level_track is not None
                        and frame.level_track is previous.level_track
                    ):
                        continuing = {
                            m: sent[2] - now
                            for m in fading
                            if (sent := self._sent.get(m)) and sent[2] > now
                        }
                        join = min(continuing.values(), default=None)
                    targets, self._native_wake = self._native_targets(
                        now, active, frame, fading, join
                    )
                    for member in continuing:
                        state = self.hass.states.get(member)
                        if member_color(state, targets[member].color) is None:
                            del targets[member]
                    # A mixed lamp can change color without stopping its dimmers.
                    if color_jumps and join != 0:
                        instant, deadline = self._native_targets(
                            now, active, frame, color_jumps, 0
                        )
                        targets.update(instant)
                        self._native_wake = min(self._native_wake, deadline)
                wake = self._native_wake
            if fixed := ready - faders:
                steady, deadline = self._steady_targets(
                    now, self.lamp.steady(active), fixed
                )
                targets.update(steady)
                wake = min(wake, deadline)
            # An outgoing child context identifies our own state echoes. A direct
            # dashboard command to a physical member carries its own user ID.
            outgoing = Context(parent_id=context.id if context else None)
            await asyncio.gather(
                *(
                    self._send(member, target, now, outgoing)
                    for member, target in targets.items()
                )
            )
            if generation == self._generation and isfinite(wake):
                self._schedule(wake)

    def _steady_targets(
        self, now: float, steady: list[Demand], ready: set[str]
    ) -> tuple[dict[str, Target], float]:
        """Ignore effects. Only switches need a wake inside a manual fade."""
        frame = resolve(now, steady)
        if self.switch_deadline:
            request, deadline = self.switch_deadline
            if now >= deadline or self.lamp.requests.get("manual") is not request:
                self.switch_deadline = None
            elif frame.owner == "manual":
                return {}, min(frame.wake, deadline)
        if (
            self._adopted
            and frame.owner == "base"
            and frame.color_owner in (None, "base")
        ):
            # Starting an effect on a newly adopted lamp leaves these members alone.
            return {}, frame.wake
        self._adopted = False
        level = next((d.level for d in steady if d.key == frame.owner), None) or 0.0
        target = level.points[-1][1] if isinstance(level, Track) else level
        color = frame.color if frame.color_owner else None
        if self._steady_target != (target, color):
            self._steady_target = target, color
            self._steady_color = (
                self._color_at(Fade(now, target, frame.color), 0)
                if self.adaptive
                else color
            )
        wake = frame.wake
        targets = {}
        for member in ready:
            if is_binary(self.hass, member):
                value, crossing = self.layout.binary(member, now, level)
                wake = min(wake, crossing)
                if member not in self._sent and self.hass.states.is_state(
                    member, STATE_ON
                ) == bool(value):
                    # A relay already on the right side of the threshold needs no command.
                    continue
            else:
                value = self.layout.brightness(member, target)
            targets[member] = Target(value, self._steady_color)
        return targets, wake

    def _native_targets(
        self,
        now: float,
        active: list[Demand],
        frame: Frame,
        ready: set[str],
        join: float | None,
    ) -> tuple[dict[str, Target], float]:
        """Plan the next native segment independently of switch deadlines."""
        # A soft join targets the scene where it will be when the fade ends.
        # A zero-length join needs a separate turn before the next fade.
        if frame.animated and join == 0:
            fade = Fade(
                min(now + 0.05, frame.wake),
                frame.level,
                frame.color,
            )
            duration = 0.0
        else:
            limit = min(join or self.limit, self.limit)
            fade = plan(now, active, self.layout.boundaries(ready), limit)
            if frame.animated:
                duration = fade.end - now
            else:
                duration = min(self.limit, join or 0, fade.end - now)
        brightness = self.layout.members(fade.level)
        wake = fade.end
        color = fade.color if frame.color_owner else None
        if self.adaptive:
            color = self._color_at(fade, duration)
        self.following_sun = self.circadian and frame.animated
        if (
            self.circadian
            and not frame.animated
            and fade.level
            and now + duration < wake
        ):
            horizon = min(_SOLAR_HORIZON, self.limit, wake - now - duration)
            future = self._color_at(fade, duration + horizon)
            self.following_sun = self._visible_shift(color, future, brightness, ready)
            # Let a command or return fade land first. On subsequent
            # updates always aim forward, even across a rounding plateau.
            if join is None:
                duration = horizon
                color = future
            if self.following_sun:
                wake = min(wake, now + max(duration, 0.05))
        targets = {
            member: Target(value, color, duration, frame.animated or join is not None)
            for member, value in zip(self.members, brightness, strict=True)
            if member in ready
        }
        return targets, wake

    async def _send(
        self,
        member: str,
        target: Target,
        now: float,
        context: Context,
    ) -> None:
        level = target.brightness
        end = now + target.duration
        color = (
            member_color(self.hass.states.get(member), target.color) if level else None
        )
        previous = self._sent.get(member)
        # A command or animation can change the deadline of an identical
        # target. A solar refresh must leave that transition alone.
        if (
            previous
            and previous[:2] == (level, color)
            and (
                not target.retime
                or previous[2] <= now
                or abs(previous[2] - end) < 0.001
            )
        ):
            return
        try:
            await self.send(member, level, color, target.duration, context)
        except (HomeAssistantError, TimeoutError) as err:
            self.forget(member)
            if member not in self.faults:
                _LOGGER.warning("Unable to control %s: %s", member, err)
            self.faults.add(member)
        else:
            self.faults.discard(member)
            self._sent[member] = level, color, end
