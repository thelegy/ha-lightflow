"""Coordinate one virtual timeline across a stable selection of HA controllers."""

import asyncio
import logging
from collections import deque
from functools import partial
from time import time
from uuid import uuid4

from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..controller import Controller
from ..engine import Layout
from .library import PRESETS, Library, read_collection
from .model import Cue, decode

_LOGGER = logging.getLogger(__name__)
_WINDOW = 5  # refill one window ahead of playback


class Playback:
    def __init__(
        self,
        library: Library,
        targets: dict[Controller, tuple[Layout, str] | None],
        key: str | None,
        speed: float,
    ):
        self.library = library
        self.runtime = library.runtime
        self.hass = library.hass
        self.dashboard = key is None
        self.key = key or "scene"
        self.speed = speed
        self.id = uuid4().hex
        self.mappings = targets
        self.active: set[Controller] = set()
        self.queue: deque[Cue] = deque()
        self.until = -1
        self.done = False
        self.timer = self.refill = None

    async def _fill(self, seconds, **fields):
        until = round(seconds * self.speed * 1e6)
        batch = await self.runtime.request(self.id, until=until, **fields)
        cues, self.done = decode(
            batch, len(self.targets), self.until, until, self.speed
        )
        self.queue.extend(cues)
        self.until = until
        if self.done:
            await self.runtime.request(self.id)

    async def async_restore(self, group):
        """Resume the wrappers still waiting for this run after registration."""
        _, animation, epoch = group
        self.mappings = {c: None for c in self.mappings if c.pending_animation is self}
        if not self.mappings:
            return
        try:
            await self.start(None, animation, None, epoch=epoch)
        except HomeAssistantError as err:
            _LOGGER.warning("Cannot restore effect %s: %s", animation, err)
            await asyncio.gather(*(c.async_refresh() for c in self.mappings))

    async def start(self, collection, animation, context, *, epoch=None):
        if self.key in ("manual", "base") or (
            self.key == "scene" and collection and not self.dashboard
        ):
            raise ServiceValidationError("Use a non-reserved animation key")
        if not 0.1 <= self.speed <= 10:
            raise ServiceValidationError("Speed must be between 0.1 and 10")
        self.targets = list(self.mappings)
        if not self.targets:
            raise ServiceValidationError("Select a dimmer supporting transitions")
        effect = animation if collection is None else f"{collection}/{animation}"
        manual = {c: c.lamp.requests.get("manual") for c in self.targets}
        for controller in self.targets:
            controller.pending_animation = self
        # Count worker startup towards a restored timeline, but start new
        # animations only once their first cues are ready.
        restoring = epoch is not None
        path = (
            PRESETS
            if collection is None
            else self.library.directory / f"{collection}.ts"
        )
        try:
            source = await self.hass.async_add_executor_job(read_collection, path)
            # A cold worker gets one retry during restore. Keep the pending
            # selection intact so a release during startup still takes effect.
            for attempt in range(2):
                requested = self.hass.loop.time()
                try:
                    await self._fill(
                        2 * _WINDOW,
                        source=source,
                        animation=animation,
                        members=len(self.targets),
                        elapsed=max(0, time() - epoch) if restoring else 0,
                    )
                    break
                except HomeAssistantError:
                    if not restoring or attempt:
                        raise
            self.active = {c for c in self.targets if c.pending_animation is self}
            if not self.active:
                await self._drop()
                return
        except (ValueError, TypeError, OSError, HomeAssistantError) as err:
            await self._drop()
            raise ServiceValidationError(f"Cannot play {effect}: {err}") from err
        finally:
            for controller in self.targets:
                if controller.pending_animation is self:
                    controller.pending_animation = None

        self.start_time = requested if restoring else self.hass.loop.time()
        if not restoring:
            epoch = time()
        # Immediate fades take over from the outgoing scene. For later cues,
        # wait until the cue itself to sample what the new scene is holding.
        self.starts: dict[Layout, float] = {}
        for cue in self.queue:
            if cue.time:
                break
            if cue.level is not None:
                for c in self._targets(cue):
                    if mapping := self.mappings[c]:
                        self._seed(mapping[0], self.start_time)
        for c in self.active:
            c.managed = True
            if self.dashboard:
                c.yielded.clear()
            # Preserve manual edits made while the worker was compiling.
            keep = (
                restoring
                or not self.dashboard
                and (
                    c.lamp.manual_target == 0
                    or c.lamp.requests.get("manual") is not manual[c]
                )
            )
            c.lamp.start_animation(
                self.key,
                partial(self.detach, c),
                effect,
                epoch,
                keep_manual=keep,
            )
        self.next_dispatch = self.start_time
        self._schedule_refill()
        await self._dispatch(initial=True, context=context, join=collection is None)

    def _targets(self, cue: Cue) -> set[Controller]:
        return (
            self.active
            if cue.member == -1
            else self.active & {self.targets[cue.member]}
        )

    def _seed(self, layout: Layout, at: float) -> None:
        # A dimmer alone cannot distinguish off from the flat part of its curve.
        if layout in self.starts:
            return
        levels = {}
        for controller in self.active:
            mapping = self.mappings[controller]
            if mapping and mapping[0] is layout:
                levels[mapping[1]] = controller.lamp.animation_frame(
                    at, takeover=at == self.start_time
                ).level
        self.starts[layout] = layout.composite_level(levels)

    def detach(self, controller):
        """A release or replacement can remove just one wrapper from a run."""
        self.active.discard(controller)
        if self.active:
            return
        if self.timer:
            self.timer.cancel()
        if self.refill:
            self.refill.cancel()
        if not self.done:
            self.hass.async_create_task(self._drop(), "Release Lightflow animation")

    async def _drop(self):
        if not self.runtime.closed:
            await self.runtime.request(self.id)

    def _schedule_refill(self):
        if not self.done and self.active:
            deadline = self.start_time + self.until / 1e6 / self.speed - _WINDOW
            self.refill = self.hass.loop.call_at(deadline, self._refill_due)

    @callback
    def _refill_due(self):
        self.hass.async_create_task(self._refill(), "Refill Lightflow animation")

    async def _refill(self):
        try:
            await self._fill(self.until / 1e6 / self.speed + _WINDOW)
        except (ValueError, TypeError, HomeAssistantError) as err:
            _LOGGER.error("Stopping animation %s: %s", self.key, err)
            targets = list(self.active)
            for controller in targets:
                controller.lamp.apply("release", self.hass.loop.time(), self.key)
            await asyncio.gather(*(c.async_refresh() for c in targets))
            return
        self._schedule_refill()
        if self.timer is None:
            self._schedule()

    def _schedule(self):
        if self.queue and self.active:
            self.timer = self.hass.loop.call_at(
                max(self.start_time + self.queue[0].time, self.next_dispatch), self._due
            )

    @callback
    def _due(self):
        self.hass.async_create_task(self._dispatch(), "Play Lightflow animation")

    async def _dispatch(self, initial=False, context=None, join=False):
        now = self.hass.loop.time()
        changed = dict.fromkeys(self.active, False) if initial else {}
        # A late timer folds missed cues into the current logical state. Never
        # replay a burst of old commands to physical bulbs.
        while self.queue and self.start_time + self.queue[0].time <= now:
            cue = self.queue.popleft()
            at = self.start_time + cue.time
            for controller in self._targets(cue):
                mapping = self.mappings[controller]
                if mapping and cue.level is not None:
                    self._seed(mapping[0], at)
                controller.lamp.animate(
                    at,
                    cue.level,
                    cue.color,
                    cue.duration,
                    mapping,
                    self.starts.get(mapping[0]) if mapping else None,
                )
                changed[controller] = (
                    changed.get(controller, False) or cue.duration == 0
                )
        self.next_dispatch = now + 0.05
        context = context or Context()
        await asyncio.gather(
            *(
                # Claim the controller before a simultaneous fade timer can
                # dispatch this cue outside the shared Zigbee context.
                self.hass.async_create_task(
                    c.async_refresh(
                        context,
                        replay=join,
                        animation_step=not join,
                        transition=0 if immediate and not join else None,
                    ),
                    eager_start=True,
                )
                for c, immediate in changed.items()
            )
        )
        self.timer = None
        self._schedule()
