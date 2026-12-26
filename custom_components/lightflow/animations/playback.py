"""Coordinate one virtual timeline across a stable selection of HA controllers."""

import asyncio
import logging
from collections import deque
from time import time
from uuid import uuid4

from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..controller import Controller
from ..runtime import ENGINE
from .library import PRESETS, Library, read_collection
from .model import Cue, decode

_LOGGER = logging.getLogger(__name__)
_WINDOW = 5  # refill one window ahead of playback


class Playback:
    def __init__(
        self,
        library: Library,
        targets: dict[Controller, tuple[object, dict] | None],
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
        self.seeding = set()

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
        waiting = list(self.mappings)
        try:
            await self.start(None, animation, None, epoch=epoch)
        except HomeAssistantError as err:
            _LOGGER.warning("Cannot restore effect %s: %s", animation, err)
            await asyncio.gather(
                *(c.async_update({"type": "refresh"}) for c in waiting)
            )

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
        self.manual = {c: c.manual_version for c in self.targets}
        self.starts = {}
        self.restoring = epoch is not None
        for controller in self.targets:
            controller.pending_animation = self
        # Count worker startup towards a restored timeline, but start new
        # animations only once their first cues are ready.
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
                        elapsed=max(0, time() - epoch) if self.restoring else 0,
                    )
                    break
                except HomeAssistantError:
                    if not self.restoring or attempt:
                        raise
            self.active = {c for c in self.targets if c.pending_animation is self}
            if not self.active:
                await self._drop()
                return
            self.start_time = requested if self.restoring else self.hass.loop.time()
            self.epoch = epoch if self.restoring else time()
            await self._dispatch(effect, context)
            self._schedule_refill()
        except asyncio.CancelledError:
            await self._stop()
            raise
        except (ValueError, TypeError, OSError, HomeAssistantError) as err:
            await self._stop()
            raise ServiceValidationError(f"Cannot play {effect}: {err}") from err
        finally:
            for controller in self.targets.copy():
                if controller is None:
                    continue
                if controller.pending_animation is self:
                    controller.pending_animation = None
                if controller.playback is not self:
                    self.detach(controller)
            self.manual.clear()

    async def _stop(self):
        # A newer run may already own the same key. Check identity under
        # each controller's lock before releasing any committed scene.
        if not self.active:
            await self._drop()
            return
        await asyncio.gather(
            *(
                c.async_update({"type": "release", "key": self.key}, run=self)
                for c in self.active.copy()
            )
        )

    async def _seed(self, group, at):
        # Invert the group once, before any member consumes its first cue.
        members = [
            {"intent": c.state["intent"], "mapping": mapping[1]}
            for c in self.active
            if (mapping := self.mappings[c]) and mapping[0] is group
        ]
        seed = await self.hass.data[ENGINE].request(
            {
                "type": "seed",
                "at": at,
                "takeover": at == self.start_time,
                "members": members,
            }
        )
        self.starts[group] = seed["level"]

    def detach(self, controller):
        """A release or replacement can remove just one wrapper from a run."""
        # Keep the original member indices, even after a partial unload.
        self.targets[self.targets.index(controller)] = None
        self.mappings.pop(controller)
        if controller.pending_animation is self:
            controller.pending_animation = None
        if controller not in self.active:
            return
        self.active.remove(controller)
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
            _LOGGER.error("Stopping Lightflow animation: %s", err)
            await self._stop()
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
        self.hass.async_create_task(self._advance(), "Play Lightflow animation")

    async def _advance(self):
        try:
            await self._dispatch()
        except HomeAssistantError as err:
            _LOGGER.error("Cannot dispatch Lightflow animation: %s", err)
            await self._stop()

    async def _dispatch(self, effect=None, context=None):
        now = self.hass.loop.time()
        changed = {c: [] for c in self.active} if effect else {}
        seeds = {}
        # A late timer folds all missed cues into a single step per wrapper.
        while self.queue and self.start_time + self.queue[0].time <= now:
            cue = self.queue.popleft()
            at = self.start_time + cue.time
            fields = {"at": at, "duration": cue.duration}
            if cue.level is not None:
                fields["level"] = cue.level
            if cue.color is not None:
                fields["color"] = cue.color
            targets = (
                self.active
                if cue.member == -1
                else self.active & {self.targets[cue.member]}
            )
            for c in targets:
                changed.setdefault(c, []).append(fields)
                mapping = self.mappings[c]
                if mapping and cue.level is not None and mapping[0] not in self.starts:
                    seeds.setdefault(mapping[0], at)
        self.next_dispatch = now + 0.05
        if seeds:
            # A delayed first brightness cue can coincide with a color
            # boundary. It will replace that alarm after the shared estimate.
            self.seeding = set(changed)
            try:
                await asyncio.gather(
                    *(self._seed(group, at) for group, at in seeds.items())
                )
            finally:
                self.seeding.clear()
        context = context or Context()
        updates = []
        for c, cues in changed.items():
            if c not in self.active:
                continue
            event = {"type": "cues", "key": self.key, "cues": cues}
            mapping = self.mappings[c]
            if effect:
                event.update(
                    type="scene",
                    effect=effect,
                    resume=self.restoring,
                    keepManual=self.manual[c] != c.manual_version,
                )
                if self.dashboard:
                    del event["key"]
                if mapping:
                    event["mapping"] = mapping[1]
            if mapping and mapping[0] in self.starts:
                event["initialLevel"] = self.starts[mapping[0]]
            # Claim the controller before a simultaneous fade timer dispatches
            # this cue outside the shared Zigbee context.
            updates.append(
                self.hass.async_create_task(
                    c.async_update(event, context, now=now, run=self),
                    eager_start=True,
                )
            )
        await asyncio.gather(*updates)
        self.timer = None
        self._schedule()
