"""One trusted VM per HA instance, separate from the animation subprocess."""

import asyncio
import json
import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

ENGINE = "lightflow.engine"
_LOGGER = logging.getLogger(__name__)


class Engine:
    """Combine sibling plans so their dispatches can share a Zigbee group."""

    def __init__(self, hass: HomeAssistant):
        self.hass = hass
        self.controllers = set()
        self._pending = []
        self._task = None
        self._vm = None
        self._closed = False
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._stop)

    async def _stop(self, event):
        self._closed = True
        await asyncio.gather(*(c.async_close() for c in self.controllers.copy()))
        await self._release()

    async def remove(self, controller):
        self.controllers.discard(controller)
        if not self.controllers:
            await self._release()

    async def _release(self):
        if self._task:
            await asyncio.shield(self._task)
        if not self.controllers and self._vm:
            vm, self._vm = self._vm, None
            await self.hass.async_add_executor_job(vm.store.close)

    async def request(self, job, forecast=None):
        if self._closed:
            raise HomeAssistantError("Lightflow is shutting down")
        future = self.hass.loop.create_future()
        self._pending.append((job, forecast, future))
        if self._task is None:
            self._task = self.hass.async_create_task(
                self._drain(), "Plan Lightflow commands", eager_start=False
            )
        return await future

    async def _drain(self):
        # This task owns the store. A cancelled service cannot interrupt a
        # sibling or let another thread enter Wasmtime while this call runs.
        try:
            while self._pending:
                batch, self._pending = self._pending, []
                try:
                    replies = await self.hass.async_add_executor_job(
                        self._run, [(job, sun) for job, sun, _ in batch]
                    )
                except Exception as err:  # noqa: BLE001 - resolve every waiting service
                    # Do not log serialized state, entity IDs or custom keys.
                    _LOGGER.error("Lightflow engine failed (%s)", type(err).__name__)
                    for _, _, future in batch:
                        if not future.done():
                            future.set_exception(
                                HomeAssistantError("Lightflow engine failed")
                            )
                    continue
                for (_, _, future), reply in zip(batch, replies, strict=True):
                    if future.done():
                        continue
                    if "error" in reply:
                        future.set_exception(ServiceValidationError(reply["error"]))
                    else:
                        future.set_result(reply)
        finally:
            self._task = None

    def _invoke(self, jobs):
        from .quickjs_vm import Bundle

        data = json.dumps(jobs, allow_nan=False, separators=(",", ":")).encode()
        if len(data) > 4 << 20:
            raise ValueError("Oversized engine input")
        if self._vm is None:
            self._vm = Bundle()
        try:
            replies = json.loads(self._vm.invoke(data))
            if len(replies) != len(jobs):
                raise ValueError("Incomplete engine response")
            return replies
        except Exception:
            self._vm.store.close()
            self._vm = None
            raise

    def _run(self, batch):
        """Bound each Wasm call even for a full window of cues on many bulbs."""
        replies = []
        group = []
        cues = 0
        for job, sun in batch:
            count = len(job.get("event", {}).get("cues", ()))
            if group and (len(group) == 32 or cues + count > 512):
                replies.extend(self._plan(group))
                group = []
                cues = 0
            group.append((job, sun))
            cues += count
        replies.extend(self._plan(group))
        return replies

    def _plan(self, batch):
        """Compile, serialize, plan and calculate solar positions off the loop."""
        replies = self._invoke([job for job, _ in batch])
        pending = []
        for i, reply in enumerate(replies):
            if times := reply.get("forecast"):
                job, forecast = batch[i]
                job["lamp"]["sun"] = forecast(times)
                pending.append(i)
        if pending:
            plans = self._invoke([batch[i][0] for i in pending])
            for i, plan in zip(pending, plans, strict=True):
                replies[i] = plan
        return replies
