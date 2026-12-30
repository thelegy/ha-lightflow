"""One lazy, supervised worker. Keep the WASM compiler off HA's event loop."""

import asyncio
import json
import logging
import sys
from importlib.util import find_spec
from pathlib import Path

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

WORKER = Path(__file__).with_name("worker.py")
_CONSOLE = logging.getLogger(f"{__package__}.console")
_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warn": logging.WARNING,
    "error": logging.ERROR,
}


def _dependency_path():
    # -I drops PYTHONPATH, including a possible HA deps directory.
    spec = find_spec("wasmtime")
    if not spec or not spec.origin:
        raise HomeAssistantError("Wasmtime is unavailable")
    return str(Path(spec.origin).parent.parent)


class CollectionError(HomeAssistantError):
    """The worker rejected the collection or its execution."""


class Runtime:
    def __init__(self, hass: HomeAssistant):
        self.hass = hass
        self.process: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self.closed = False
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.close)

    async def close(self, event):
        self.closed = True
        async with self.lock:
            await self._kill()

    async def _kill(self):
        process, self.process = self.process, None
        if process is not None:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.wait()

    async def request(self, run: str, **fields):
        async with self.lock:
            if self.closed:
                raise HomeAssistantError("Lightflow is shutting down")
            try:
                async with asyncio.timeout(30 if "source" in fields else 5):
                    if self.process is None or self.process.returncode is not None:
                        if "source" not in fields:
                            if not fields:
                                return None
                            raise HomeAssistantError("Animation worker stopped")
                        path = await self.hass.async_add_executor_job(_dependency_path)
                        self.process = await asyncio.create_subprocess_exec(
                            sys.executable,
                            "-I",
                            str(WORKER),
                            path,
                            stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.PIPE,
                            limit=2**20,
                        )
                    process = self.process
                    line = json.dumps({"id": run, **fields})
                    process.stdin.write(line.encode() + b"\n")
                    await process.stdin.drain()
                    reply = json.loads(await process.stdout.readline())
            except asyncio.CancelledError:
                await self._kill()
                raise
            except (TimeoutError, OSError, ValueError, RecursionError) as exc:
                await self._kill()
                raise HomeAssistantError(f"Animation worker failed: {exc}") from exc
            for level, at, message in reply.get("logs", ()):
                _CONSOLE.log(
                    _LEVELS[level],
                    "[%s @ %.6fs] %s",
                    reply["label"],
                    at,
                    " ".join(message.splitlines()),
                )
            if "error" in reply:
                raise CollectionError(reply["error"])
            return reply["batch"]
