"""One monotonic timer and one serialized writer per virtual lamp."""

import asyncio
import logging
from collections.abc import Callable, Mapping
from math import inf, isfinite
from typing import Any

from homeassistant.const import STATE_ON
from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError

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
        self.faults: set[str] = set()
        self.yielded: set[str] = set()
        self._sent: dict[str, tuple[int, Color | None, float]] = {}
        self._timer: asyncio.TimerHandle | None = None
        self._lock = asyncio.Lock()
        self._generation = 0
        self._closed = False

    def _daylight(self) -> float:
        sun = self.hass.states.get("sun.sun")
        elevation = sun.attributes.get("elevation") if sun else None
        if not isinstance(elevation, (float, int)):
            return 0.5
        return min(1.0, max(0.0, (elevation + 6) / 36))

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

    def _cancel_timer(self) -> None:
        self._generation += 1
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.next_wake = inf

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
            color = fade.color if frame.color_owner else None
            if self.adaptive:
                color = adjust_color(
                    fade.color,
                    self._daylight() if self.circadian else 1,
                    fade.level if self.dim_to_warm else 1,
                )
            brightness = self.layout.members(fade.level)
            # An outgoing child context identifies our own state echoes. A direct
            # dashboard command to a physical member carries its own user ID.
            outgoing = Context(parent_id=context.id if context else None)
            await asyncio.gather(
                *(
                    self._send(
                        member, value, color if value else None, duration, now, outgoing
                    )
                    for member, value in zip(self.members, brightness, strict=True)
                    if member in ready
                )
            )
            if generation == self._generation and isfinite(fade.end):
                self.next_wake = fade.end
                self._timer = self.hass.loop.call_at(fade.end, self._wake, generation)

    async def _send(
        self,
        member: str,
        level: int,
        color: Color | None,
        duration: float,
        now: float,
        context: Context,
    ) -> None:
        end = now + duration
        color = member_color(self.hass.states.get(member), color)
        previous = self._sent.get(member)
        # Compare what the bulb can render. Even an identical target needs
        # replacing when its in-flight transition has a different deadline.
        if (
            previous
            and previous[:2] == (level, color)
            and (previous[2] <= now or abs(previous[2] - end) < 0.001)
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
