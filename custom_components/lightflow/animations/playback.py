"""Coordinate one virtual timeline across a stable selection of HA controllers."""

import asyncio
import logging
from collections import deque
from functools import partial
from math import inf, isclose
from time import time
from uuid import uuid4

from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..controller import Controller
from ..engine import Layout
from .expression import Expression, same_color, transitions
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
        # Faster runs should refill more often, within the same VM work budget.
        self.window = _WINDOW / max(1, speed)
        self.id = uuid4().hex
        self.mappings = targets
        self.active: set[Controller] = set()
        self.queue: deque[Cue] = deque()
        # A newer cue replaces only this lamp's remaining pieces for its channel.
        self.pieces: dict[tuple[Controller, bool], deque[Cue]] = {}
        self.sources = {}
        self.saved = {}
        self.until = -1
        self.done = False
        self.dispatching = False
        self.timer = self.refill = None

    def _next(self) -> tuple[float, tuple[Controller, bool] | None]:
        # Worker cues win ties so a replacement can cancel a due subdivision.
        at = self.queue[0].time if self.queue else inf
        key = None
        for channel, pending in self.pieces.items():
            if pending[0].time < at:
                at, key = pending[0].time, channel
        return at, key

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

    async def start(self, collection, animation, context, *, epoch=None, seed=None):
        if self.key in ("manual", "base") or (
            self.key == "scene" and collection and not self.dashboard
        ):
            raise ServiceValidationError("Use a non-reserved animation key")
        if not 0.1 <= self.speed <= 10:
            raise ServiceValidationError("Speed must be between 0.1 and 10")
        self.targets = list(self.mappings)
        self.indices = {c: i for i, c in enumerate(self.targets)}
        if not self.targets:
            raise ServiceValidationError("Select a dimmer supporting transitions")
        effect = animation if collection is None else f"{collection}/{animation}"
        if collection and seed is None:
            _LOGGER.debug("Playing %s with random seed %s", effect, self.id)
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
                        2 * self.window,
                        source=source,
                        animation=animation,
                        members=len(self.targets),
                        seed=seed,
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
        levels, colors = set(), set()
        for cue in self.queue:
            if cue.time:
                break
            if cue.level is not None:
                levels.update(self._targets(cue))
            if cue.color is not None:
                colors.update(self._targets(cue))
        for c in levels:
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
            outgoing = c.lamp.animation_frame(self.start_time, takeover=not keep)
            c.lamp.start_animation(
                self.key,
                partial(self.detach, c),
                effect,
                epoch,
                keep_manual=keep,
                initial_level=outgoing.level if c in levels else None,
                initial_color=outgoing.color if c in colors else None,
            )
        self.next_dispatch = self.start_time
        self.dispatching = True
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
        for tint in (False, True):
            self.pieces.pop((controller, tint), None)
            self.saved.pop((controller, tint), None)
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
            deadline = self.start_time + self.until / 1e6 / self.speed - self.window
            self.refill = self.hass.loop.call_at(deadline, self._refill_due)

    @callback
    def _refill_due(self):
        self.hass.async_create_task(self._refill(), "Refill Lightflow animation")

    async def _refill(self):
        try:
            await self._fill(self.until / 1e6 / self.speed + self.window)
        except (ValueError, TypeError, HomeAssistantError) as err:
            _LOGGER.error("Stopping animation %s: %s", self.key, err)
            targets = list(self.active)
            for controller in targets:
                controller.lamp.apply("release", self.hass.loop.time(), self.key)
            await asyncio.gather(*(c.async_refresh() for c in targets))
            return
        self._schedule_refill()
        # A dispatch awaiting lamp I/O will schedule the next cue when it
        # finishes, including any earlier deadline this refill just added.
        if self.dispatching:
            return
        # A long curve can already have a pending subdivision beyond the
        # previous lookahead window. New cues may need to run before it.
        if (
            self.timer
            and self.queue
            and self.start_time + self.queue[0].time < self.timer.when()
        ):
            self.timer.cancel()
            self.timer = None
        if self.timer is None:
            self._schedule()

    def _schedule(self):
        at, _ = self._next()
        if at != inf and self.active:
            self.timer = self.hass.loop.call_at(
                max(self.start_time + at, self.next_dispatch), self._due
            )

    @callback
    def _due(self):
        self.timer = None
        self.dispatching = True
        self.hass.async_create_task(self._dispatch(), "Play Lightflow animation")

    def _apply(self, controller, cue, at, mapping, jumps):
        lamp = controller.lamp
        initial = self.starts.get(mapping[0]) if mapping else None
        if not cue.duration:
            if cue.level is not None:
                jumps.add("brightness")
            if cue.color is not None:
                jumps.add("color")
        if not isinstance(cue.level, Expression) and not isinstance(
            cue.color, Expression
        ):
            lamp.animate(at, cue.level, cue.color, cue.duration, mapping, initial)
            return

        for tint, expr in ((False, cue.level), (True, cue.color)):
            if expr is None:
                continue
            current = (
                lamp.animation_frame(at).color
                if tint
                else lamp.animation_level(at, initial)
            )
            key = (controller, tint)
            # All slices of an operator use the same unmasked starting state.
            if expr.seed is not None and (
                key not in self.sources or self.sources[key][0] != expr.seed
            ):
                self.sources[key] = (expr.seed, current)
            source = self.sources[key][1] if expr.seed is not None else current
            sample, self.saved[key], crossings = expr.bind(
                source, self.saved.get(key, {})
            )
            start = sample(0)
            jump = (
                not same_color(start, current)
                if tint
                else not isclose(start, current, abs_tol=1e-8)
            )
            if jump:
                lamp.animate(
                    at,
                    None if tint else start,
                    start if tint else None,
                    0,
                    mapping,
                    initial,
                )
                jumps.add("color" if tint else "brightness")
            for offset, target, duration in transitions(
                sample, cue.duration, tint, crossings
            ):
                level, color = (None, target) if tint else (target, None)
                if not offset:
                    lamp.animate(at, level, color, duration, mapping, initial)
                else:
                    self.pieces.setdefault(key, deque()).append(
                        Cue(
                            cue.time + offset,
                            self.indices[controller],
                            level,
                            color,
                            duration,
                        )
                    )

    async def _dispatch(self, initial=False, context=None, join=False):
        now = self.hass.loop.time()
        changed = {c: set() for c in self.active} if initial else {}
        # A late timer folds missed cues into the current logical state. Never
        # replay a burst of old commands to physical bulbs.
        while True:
            offset, piece = self._next()
            at = self.start_time + offset
            if at > now:
                break
            if piece is None:
                cue = self.queue.popleft()
            else:
                pending = self.pieces[piece]
                cue = pending.popleft()
                if not pending:
                    del self.pieces[piece]
            for controller in self._targets(cue):
                if piece is None:
                    if cue.level is not None:
                        self.pieces.pop((controller, False), None)
                    if cue.color is not None:
                        self.pieces.pop((controller, True), None)
                mapping = self.mappings[controller]
                if mapping and cue.level is not None:
                    self._seed(mapping[0], at)
                self._apply(
                    controller, cue, at, mapping, changed.setdefault(controller, set())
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
                        animation_jumps=None if join else jumps,
                    ),
                    eager_start=True,
                )
                for c, jumps in changed.items()
            )
        )
        self.dispatching = False
        self._schedule()
