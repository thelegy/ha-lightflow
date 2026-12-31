"""One bounded lighting engine per HA instance."""

import asyncio
import json
import logging
from collections import deque
from itertools import batched

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

ENGINE = "lightflow.engine"
_LOGGER = logging.getLogger(__name__)
_CONSOLE = logging.getLogger(f"{__package__}.animations.console")
_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warn": logging.WARNING,
    "error": logging.ERROR,
}


class Engine:
    """Combine sibling plans so their dispatches can share a Zigbee group."""

    def __init__(self, hass: HomeAssistant):
        self.hass = hass
        self.controllers = set()
        self._pending = deque()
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

    def detach(self, run, index):
        if not self._closed:
            self._enqueue({"type": "detach", "run": run, "index": index}, None, None)

    async def request(self, job, forecast=None):
        if self._closed:
            raise HomeAssistantError("Lightflow is shutting down")
        future = self.hass.loop.create_future()
        self._enqueue(job, forecast, future)
        return await future

    def _enqueue(self, job, forecast, future):
        self._pending.append((job, forecast, future))
        if self._task is None:
            self._task = self.hass.async_create_task(
                self._drain(), "Plan Lightflow commands", eager_start=False
            )

    async def _drain(self):
        # This task owns the store. A cancelled service cannot interrupt a
        # sibling or let another thread enter Wasmtime while this call runs.
        try:
            while self._pending:
                # Give each collection load its own fuel budget so a bad
                # file cannot fail sibling plans arriving on the same turn.
                batch = [self._pending.popleft()]
                if "source" not in batch[0][0]:
                    while self._pending and "source" not in self._pending[0][0]:
                        batch.append(self._pending.popleft())
                had_vm = self._vm is not None
                try:
                    replies = await self.hass.async_add_executor_job(
                        self._plan, [(job, sun) for job, sun, _ in batch]
                    )
                except Exception as err:  # noqa: BLE001 - resolve every waiting service
                    # Do not log serialized state, entity IDs or custom keys.
                    _LOGGER.error("Lightflow engine failed (%s)", type(err).__name__)
                    if had_vm and self._vm is None and not self._closed:
                        # Even a finished animation holds its curve inside the VM.
                        for run in {c.playback for c in self.controllers} - {None}:
                            self.hass.async_create_task(
                                run.stop(), "Release interrupted Lightflow scene"
                            )
                    for _, _, future in batch:
                        if future and not future.done():
                            future.set_exception(
                                HomeAssistantError("Lightflow engine failed")
                            )
                    continue
                for (_, _, future), reply in zip(batch, replies, strict=True):
                    if not future or future.done():
                        continue
                    if "error" in reply:
                        future.set_exception(ServiceValidationError(reply["error"]))
                    else:
                        future.set_result(reply)
        finally:
            self._task = None

    def _invoke(self, jobs):
        # Bound each VM call, then resolve all siblings on the same loop turn.
        return [reply for group in batched(jobs, 32) for reply in self._batch(group)]

    def _batch(self, jobs):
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
            for reply in replies:
                for label, level, at, message in reply.pop("logs", ()):
                    _CONSOLE.log(
                        _LEVELS[level],
                        "[%s @ %.6fs] %s",
                        label,
                        at,
                        " ".join(message.splitlines()),
                    )
            return replies
        except Exception:
            self._vm.store.close()
            self._vm = None
            raise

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
