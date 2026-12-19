"""One monotonic timer and one serialized writer per virtual lamp."""

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import timedelta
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
    CONF_MEMBERS,
    CONF_OVERLAP,
    CONF_WEIGHTS,
)
from .engine import Color, Fade, Frame, Layout, plan, resolve
from .lamp import Lamp
from .output import adjust_color, async_send, available, member_color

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


class Controller:
    """Retarget hardware at decision boundaries, never on a frame tick."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: Mapping[str, Any],
        publish: Callable[[Frame], None],
    ) -> None:
        self.hass = hass
        self.members: list[str] = config[CONF_MEMBERS]
        ratings = config.get(CONF_WEIGHTS, {})
        self.layout = Layout(
            tuple(ratings.get(member, 1) for member in self.members),
            config.get(CONF_OVERLAP, 0) / 100,
        )
        self.circadian: bool = config[CONF_CIRCADIAN]
        self.dim_to_warm: bool = config.get(CONF_DIM_TO_WARM, self.circadian)
        self.adaptive = self.circadian or self.dim_to_warm
        self.limit: float = config[CONF_FADE_LIMIT]
        self.join: float = config[CONF_JOIN_TIME]
        self.publish = publish
        self.lamp = Lamp()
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

    def _daylight(self, seconds: float) -> float:
        """Project from HA's last reading, which can be several fades old."""
        sun = self.hass.states.get("sun.sun")
        if sun is None or (angle := sun_elevation(sun)) is None:
            return 0.5
        observer = get_astral_observer(self.hass)
        end = dt_util.utcnow() + timedelta(seconds=seconds)
        angle += elevation(observer, end) - elevation(observer, sun.last_updated)
        return min(1.0, max(0.0, (angle + 6) / 36))

    def _color_at(self, fade: Fade, seconds: float) -> Color:
        return adjust_color(
            fade.color,
            self._daylight(seconds) if self.circadian else 1,
            fade.level if self.dim_to_warm else 1,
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
        level = 0.0
        color = None
        for member, weight in zip(self.members, self.layout.weights, strict=True):
            state = self.hass.states.get(member)
            if state and state.state == STATE_ON:
                level += weight * (state.attributes.get("brightness") or 255)
                if color is None and not self.adaptive:
                    color = _observed_color(state)
        self.lamp.adopt(level / (255 * sum(self.layout.weights)), color)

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
        if generation == self._generation:
            self.hass.async_create_task(self.async_refresh(), "Lightflow fade")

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
        self._cancel_timer()
        async with self._lock:
            pass

    async def async_refresh(
        self,
        context: Context | None = None,
        *,
        transition: float | None = None,
        replay: bool = False,
    ) -> None:
        """Reconcile the latest intent, discarding changes superseded while busy."""
        solar_end = self.next_wake if self.following_sun else None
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
            frame = self.frame = resolve(now, active)
            self.publish(frame)
            blackout = any(d.source == "blackout" for d in active)
            ready = {
                m
                for m in self.members
                if (blackout or m not in self.yielded)
                and available(self.hass.states.get(m))
            }
            if not self.managed or not ready:
                return

            changed = previous is None or (previous.owner, previous.color_owner) != (
                frame.owner,
                frame.color_owner,
            )
            join = self.join if changed or replay else None
            if blackout:
                join = 0
            elif transition is not None:
                # An immediate dashboard change may leave the other channel
                # moving. Apply the edit before planning the remaining track.
                join = transition
            elif context is not None and join is None and not frame.animated:
                # Renewals and hidden requests must not restart a solar fade.
                if (
                    solar_end is not None
                    and now < solar_end <= frame.wake
                    and previous
                    and not previous.animated
                    and (previous.level, previous.color) == (frame.level, frame.color)
                ):
                    self.following_sun = True
                    self._schedule(solar_end)
                    return
                # A changed target under the same key takes effect immediately.
                join = 0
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
                fade = plan(now, active, self.layout, limit)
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
                self.following_sun = self._visible_shift(
                    color, future, brightness, ready
                )
                # Let a command or return fade land first. On subsequent
                # updates always aim forward, even across a rounding plateau.
                if join is None:
                    duration = horizon
                    color = future
                if self.following_sun:
                    wake = min(wake, now + max(duration, 0.05))
            # An outgoing child context identifies our own state echoes. A direct
            # dashboard command to a physical member carries its own user ID.
            outgoing = Context(parent_id=context.id if context else None)
            await asyncio.gather(
                *(
                    self._send(
                        member,
                        value,
                        color if value else None,
                        duration,
                        now,
                        outgoing,
                        retime=frame.animated or join is not None,
                    )
                    for member, value in zip(self.members, brightness, strict=True)
                    if member in ready
                )
            )
            if generation == self._generation and isfinite(wake):
                self._schedule(wake)

    async def _send(
        self,
        member: str,
        level: int,
        color: Color | None,
        duration: float,
        now: float,
        context: Context,
        *,
        retime: bool,
    ) -> None:
        end = now + duration
        color = member_color(self.hass.states.get(member), color)
        previous = self._sent.get(member)
        # A command or animation can change the deadline of an identical
        # target. A solar refresh must leave that transition alone.
        if (
            previous
            and previous[:2] == (level, color)
            and (not retime or previous[2] <= now or abs(previous[2] - end) < 0.001)
        ):
            return
        try:
            await async_send(self.hass, member, level, color, duration, context)
        except (HomeAssistantError, TimeoutError) as err:
            self.forget(member)
            if member not in self.faults:
                _LOGGER.warning("Unable to control %s: %s", member, err)
            self.faults.add(member)
        else:
            self.faults.discard(member)
            self._sent[member] = level, color, end
