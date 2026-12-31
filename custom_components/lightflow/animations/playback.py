"""Bind an ordered selection of HA controllers to one engine timeline."""

import asyncio
import logging
from time import time
from uuid import uuid4

from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..controller import Controller
from ..runtime import ENGINE
from .library import PRESETS, Library, read_collection

_LOGGER = logging.getLogger(__name__)


class Playback:
    def __init__(
        self,
        library: Library,
        targets: dict[Controller, dict | None],
        key: str | None,
        speed: float,
    ):
        self.library = library
        self.hass = library.hass
        self.dashboard = key is None
        self.key = key or "scene"
        self.speed = speed
        self.id = uuid4().hex
        self.mappings = targets
        self.indices = {}
        self._alarm = None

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

    async def start(
        self, collection, animation, context, *, epoch=None, transition=None, level=None
    ):
        if self.key in ("manual", "base") or (
            self.key == "scene" and collection and not self.dashboard
        ):
            raise ServiceValidationError("Use a non-reserved animation key")
        if not 0.1 <= self.speed <= 10:
            raise ServiceValidationError("Speed must be between 0.1 and 10")
        if not self.mappings:
            raise ServiceValidationError("Select a dimmer supporting transitions")
        effect = animation if collection is None else f"{collection}/{animation}"
        path = (
            PRESETS
            if collection is None
            else self.library.directory / f"{collection}.ts"
        )
        manual = {c: c.manual_version for c in self.mappings}
        for c in manual:
            c.pending_animation = self
        try:
            source = await self.hass.async_add_executor_job(read_collection, path)
            if not any(c.pending_animation is self for c in manual):
                return
            self.indices = {c: i for i, c in enumerate(manual)}
            requested = self.hass.loop.time()
            await self.hass.data[ENGINE].request(
                {
                    "type": "start",
                    "run": self.id,
                    "source": source,
                    "label": f"{path.stem}/{animation}",
                    "animation": animation,
                    "counts": [len(c.members) for c in manual],
                    "elapsed": max(0, time() - epoch) if epoch is not None else 0,
                    "speed": self.speed,
                    "seed": int(self.id[:8], 16),
                }
            )
            # A restored clock includes preparation time. A new play starts
            # only once all the lamps can use the prepared timeline.
            now = self.hass.loop.time()
            start = requested if epoch is not None else now
            self.epoch = epoch if epoch is not None else time()
            context = context or Context()
            updates = []
            for c, version in manual.items():
                if c.pending_animation is not self:
                    continue
                event = {
                    "type": "scene",
                    "effect": effect,
                    "resume": epoch is not None,
                    "keepManual": version != c.manual_version,
                    "playback": {
                        "run": self.id,
                        "index": self.indices[c],
                        "start": start,
                    },
                }
                if not self.dashboard:
                    event["key"] = self.key
                if transition is not None:
                    event["transition"] = transition
                if level is not None:
                    event["level"] = level
                if mapping := self.mappings[c]:
                    event["mapping"] = mapping
                updates.append(c.async_update(event, context, now=now, run=self))
            await asyncio.gather(*updates)
        except asyncio.CancelledError:
            await self.stop()
            raise
        except (ValueError, TypeError, OSError, HomeAssistantError) as err:
            await self.stop()
            raise ServiceValidationError(f"Cannot play {effect}: {err}") from err
        finally:
            for c in manual:
                if c.pending_animation is self:
                    c.pending_animation = None
                if c.playback is not self:
                    self.detach(c)

    async def stop(self):
        await asyncio.gather(
            *(
                c.async_update({"type": "release", "key": self.key}, run=self)
                for c in list(self.indices)
            )
        )

    def detach(self, controller):
        """Leave the other lamps at their original indices."""
        if (index := self.indices.pop(controller, None)) is not None:
            self.mappings.pop(controller)
            self.hass.data[ENGINE].detach(self.id, index)

    def alarm(self):
        """Sample simultaneous lamps at the same instant for Zigbee routing."""
        if self._alarm is None:
            self._alarm = Context(), self.hass.loop.time()
            self.hass.loop.call_soon(setattr, self, "_alarm", None)
        return self._alarm
