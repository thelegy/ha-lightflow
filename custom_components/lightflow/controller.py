"""Serialize lamp events, own the HA alarm and dispatch engine commands."""

import asyncio
import logging
from datetime import timedelta
from functools import partial
from math import isfinite

from astral.sun import elevation  # type: ignore[import-untyped]
from homeassistant.components.light import ColorMode
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.sun import get_astral_observer
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CIRCADIAN,
    CONF_DEFAULT_TRANSITION,
    CONF_DIM_TO_WARM,
    CONF_FADE_LIMIT,
    CONF_JOIN_TIME,
    CONF_MAPPINGS,
    CONF_MEMBERS,
    DEFAULT_TRANSITION,
    SCENES,
)
from .controls import Controls
from .curves import CURVES, FIELDS
from .output import async_send, available, observe
from .runtime import ENGINE, Engine

_LOGGER = logging.getLogger(__name__)


def _forecast(observer, reported, angle, utc, now, times):
    """Run on the executor for the exact endpoints requested by the planner."""
    try:
        anchor = elevation(observer, reported)
        samples = []
        for at in times:
            predicted = elevation(observer, utc + timedelta(seconds=at - now))
            value = angle + (predicted - anchor)
            if not isfinite(value):
                raise ValueError("Non-finite solar forecast")
            samples.append([at, value])
        return samples
    except Exception as err:  # noqa: BLE001 - optional predictions share a batch
        _LOGGER.debug("Using observed sun elevation (%s)", type(err).__name__)
        return [[now, angle]]


class Controller:
    """One immutable engine snapshot and one ordered writer per virtual light."""

    def __init__(self, hass: HomeAssistant, config, publish):
        self.hass = hass
        self.engine: Engine = hass.data[ENGINE]
        self.send = partial(async_send, hass)
        self.members = config[CONF_MEMBERS]
        self.mappings = config.get(CONF_MAPPINGS, {})
        self.circadian = config[CONF_CIRCADIAN]
        self.curve_ids = tuple(config.get(k) for k in FIELDS)
        self.settings = {
            "circadian": self.circadian,
            "dimToWarm": config.get(CONF_DIM_TO_WARM, self.circadian),
            "fadeLimit": config[CONF_FADE_LIMIT],
            "joinTime": config[CONF_JOIN_TIME],
            "defaultTransition": config.get(
                CONF_DEFAULT_TRANSITION, DEFAULT_TRANSITION
            ),
        }
        self.publish = publish
        self.state = self.stored = None
        self.controls = Controls()
        self.faults: set[str] = set()
        self.pending_animation = self.playback = None
        self.manual_version = 0
        self._timer = None
        self._lock = asyncio.Lock()
        self._closed = False

    def observations(self):
        return observe(self.hass, self.members, self.mappings)

    def restore(self, saved, resume):
        """Load the steady input and seed arbitration before waiting for cues."""
        self.controls, overrides = Controls.restore(
            saved, self.circadian or self.settings["dimToWarm"]
        )
        return {
            "type": "restore",
            "overrides": overrides,
            "blackouts": saved.get("blackouts", []),
            "learnColor": saved.get("learn_color", False),
            "defer": resume,
        }

    def _snapshot(self, event, now, controls):
        library = self.hass.data.get(CURVES, {})
        daylight, dimming = (
            library.get(k, {}).get("segments", []) for k in self.curve_ids
        )
        outputs, modes, low, high = self.observations()
        lamp = {
            **self.settings,
            "members": outputs,
            "daylightCurve": daylight,
            "dimmingCurve": dimming,
        }
        forecast = None
        if self.circadian and available(sun := self.hass.states.get("sun.sun")):
            angle = sun.attributes.get("elevation")
            if type(angle) in (int, float) and isfinite(angle):
                lamp["sun"] = angle
                forecast = partial(
                    _forecast,
                    get_astral_observer(self.hass),
                    sun.last_updated,
                    angle,
                    dt_util.utcnow(),
                    self.hass.loop.time(),
                )
        job = {
            "type": "step",
            "now": now,
            "event": event,
            "state": self.state,
            "input": controls.snapshot(),
            "lamp": lamp,
            "failed": list(self.faults),
            "chromatic": ColorMode.HS in modes,
        }
        if ColorMode.COLOR_TEMP in modes:
            job["kelvin"] = [low, high]
        return job, forecast

    async def async_curve_changed(self, key: str) -> None:
        if key in self.curve_ids and self.state and self.state["managed"]:
            await self.async_update({"type": "curves"})

    @callback
    def _wake(self):
        run = self.playback
        context, now = run.alarm() if run else (None, None)
        self.hass.async_create_task(
            self.async_update(
                {"type": "tick"}, context, now=now, run=run, alarm=self._timer
            ),
            "Lightflow fade",
        )

    def _schedule(self, wake):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if wake is not None and not self._closed:
            self._timer = self.hass.loop.call_at(wake, self._wake)

    async def async_close(self) -> None:
        """Stop subscriptions and alarms, and drain writes already in flight."""
        self._closed = True
        self.pending_animation = None
        if self.playback:
            self.playback.detach(self)
            self.playback = None
        self._schedule(None)
        async with self._lock:
            await self.engine.remove(self)

    async def async_update(
        self, event, context=None, *, now=None, run=None, alarm=None
    ):
        """Apply each edit once. A failed or cancelled plan leaves the old alarm intact."""
        at = self.hass.loop.time() if now is None else now
        delayed = self._lock.locked()
        async with self._lock:
            if self._closed:
                return
            if alarm is not None and self._timer is not alarm:
                return
            starting = event["type"] == "scene"
            if run and run is not (
                self.pending_animation if starting else self.playback
            ):
                return
            controls, event = self.controls.edit(event, self.state, at)
            planned = self.hass.loop.time() if delayed else at
            try:
                # If evaluation crossed a deadline, replay from the uncommitted
                # snapshot once. The normal alarm handles further late ticks.
                for attempt in range(2):
                    job, forecast = self._snapshot(event, planned, controls)
                    if planned != at:
                        job["at"] = at
                    result = await self.engine.request(job, forecast)
                    if self._closed:
                        return
                    if starting and (
                        self.pending_animation is not run or "display" not in result
                    ):
                        return
                    now = self.hass.loop.time()
                    wake = result["state"]["wake"]
                    if attempt or "display" not in result or wake is None or wake > now:
                        break
                    planned = now
            except (asyncio.CancelledError, HomeAssistantError) as err:
                if (
                    alarm is not None
                    and run
                    and isinstance(err, ServiceValidationError)
                ):
                    _LOGGER.error("Stopping Lightflow animation: %s", err)
                    self.hass.async_create_task(run.stop(), "Stop Lightflow animation")
                    return
                if alarm is not None:
                    self._schedule(self.hass.loop.time() + 1)
                raise
            self.state = state = result["state"]
            if result.get("recallLevel"):
                controls = controls.recall_level()
            if base := result.get("adoption"):
                controls = controls.adopt(base)
            self.controls = controls
            if state["managed"]:
                self.stored = {
                    **controls.snapshot(),
                    "blackouts": [
                        d["key"]
                        for d in state["intent"]["requests"]
                        if d["source"] == "blackout" and "until" not in d
                    ],
                }
                if state["learnColor"] and "color" not in controls.base:
                    self.stored["learn_color"] = True
            scene = state["intent"]["scene"]
            if self.playback and (starting or not scene):
                self.playback.detach(self)
                self.playback = None
            if starting and scene:
                self.playback = run
            if self.stored and scene and scene["effect"] in SCENES:
                self.stored["scene"] = {
                    "key": scene["key"],
                    "preset": scene["effect"],
                    "start": self.playback.epoch,
                    "overrides": state["intent"]["overrides"],
                }
            if display := result.get("display"):
                self._schedule(state["wake"])
                self.publish(display, context)
            if commands := result["commands"]:
                outgoing = Context(parent_id=context.id if context else None)
                try:
                    await asyncio.gather(
                        *(self._send(cmd, outgoing, planned) for cmd in commands)
                    )
                except asyncio.CancelledError:
                    # Dispatch may have ended before acknowledgement. Never
                    # suppress a later retry on an uncertain command.
                    self.faults.update(command["id"] for command in commands)
                    raise

    async def _send(self, command, context, planned):
        index = command["id"]
        member = self.members[int(index)]
        color = command["color"]
        if isinstance(color, list):
            color = tuple(color)
        try:
            elapsed = self.hass.loop.time() - planned
            duration = max(0, command["duration"] - elapsed)
            await self.send(member, command["brightness"], color, duration, context)
        except Exception as err:  # noqa: BLE001 - isolate platform failures by member
            if index not in self.faults:
                _LOGGER.warning("Unable to control %s: %s", member, err)
            self.faults.add(index)
        else:
            self.faults.discard(index)
