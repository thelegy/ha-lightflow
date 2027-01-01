"""Discover SDK registrations in the lighting engine."""

import logging
import re
from datetime import timedelta
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval

from ..runtime import ENGINE

LIBRARY = "lightflow_animations"
PRESETS = Path(__file__).with_name("presets.ts")
COLLECTION = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")
_LOGGER = logging.getLogger(__name__)


def read_collection(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"No animation collection {path.name}")
    with path.open("rb") as file:
        data = file.read(65537)
    if len(data) > 65536:
        raise ValueError("Animation collection exceeds 64 KiB")
    return data.decode()


def _inventory(directory: Path):
    files = {}
    for path in directory.glob("*.ts"):
        if not COLLECTION.fullmatch(path.stem) or path.is_symlink():
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        files[path] = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
    return files


class Library:
    def __init__(self, hass: HomeAssistant):
        self.hass = hass
        self.directory = Path(hass.config.path("lightflow"))
        self.effects: dict[str, tuple[str, str]] = {}
        self.restoring = {}
        self._files = {}
        self._scanning = False

    def setup(self):
        # A cold engine or a large library must not hold up the light platform.
        self.hass.async_create_task(self.scan(), "Discover Lightflow effects")
        async_track_time_interval(
            self.hass, self.scan, timedelta(seconds=5), cancel_on_shutdown=True
        )

    async def scan(self, now=None):
        if self._scanning:
            return
        self._scanning = True
        try:
            files = await self.hass.async_add_executor_job(_inventory, self.directory)
            discovered = {}
            for path, stamp in sorted(files.items()):
                if path in self._files and self._files[path][0] == stamp:
                    discovered[path] = self._files[path]
                    continue
                try:
                    source = await self.hass.async_add_executor_job(
                        read_collection, path
                    )
                    reply = await self.hass.data[ENGINE].request(
                        {"type": "discover", "source": source, "label": path.name}
                    )
                    ids = reply["ids"]
                except (ValueError, HomeAssistantError) as err:
                    _LOGGER.warning("Cannot discover %s: %s", path.name, err)
                    ids = []
                except OSError as err:
                    _LOGGER.warning("Will retry discovery of %s: %s", path.name, err)
                    continue
                discovered[path] = (stamp, ids)
            self._files = discovered
            effects = {
                f"{path.stem}/{name}": (path.stem, name)
                for path, (_, ids) in discovered.items()
                for name in ids
            }
            if effects != self.effects:
                self.effects = effects
                async_dispatcher_send(self.hass, LIBRARY)
        finally:
            self._scanning = False
