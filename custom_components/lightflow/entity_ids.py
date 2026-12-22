"""Move registered lights while keeping stable keys for composite mappings."""

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MAX_LENGTH_STATE_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import entity_registry as er

from .const import CONF_MEMBERS, DOMAIN, wrapper_id

TAKE_OVER = "take_over_ids"
TRANSFERS = "id_transfers"
_LOGGER = logging.getLogger(__name__)


def physical_ids(entry: ConfigEntry) -> dict[str, str]:
    """Resolve stable member keys to physical targets, including on legacy lamps."""
    transfers = entry.data.get(TRANSFERS, {})
    return {
        key: key + "_raw" if key in transfers else key
        for key in entry.data[CONF_MEMBERS]
    }


def plan_transfers(
    hass: HomeAssistant, entry: ConfigEntry | None, keys: list[str], enabled: bool
):
    """Check all destinations before saving. Keep old records until restoration."""
    registry = er.async_get(hass)
    transfers = dict(entry.data.get(TRANSFERS, {})) if entry else {}
    for key in keys:
        if not enabled or key in transfers or not key.startswith("light."):
            continue
        source = registry.async_get(key)
        if not source:
            continue
        raw = key + "_raw"
        if (
            registry.async_get(raw)
            or not hass.states.async_available(raw)
            or len(raw) > MAX_LENGTH_STATE_ENTITY_ID
        ):
            return None
        wrapper = (
            registry.async_get_entity_id(
                "light", DOMAIN, wrapper_id(entry.entry_id, key)
            )
            if entry
            else None
        )
        transfers[key] = {"source": source.id, "wrapper": wrapper}
    return transfers


async def sync_transfers(
    hass: HomeAssistant, entry: ConfigEntry, *, remove: bool = False
):
    """Run with wrappers unloaded, before adding entities at their new IDs."""
    registry = er.async_get(hass)
    keep = {}
    for key, record in entry.data.get(TRANSFERS, {}).items():
        raw = key + "_raw"
        source = registry.async_get(record["source"])
        wrapper = registry.async_get_entity_id(
            "light", DOMAIN, wrapper_id(entry.entry_id, key)
        )
        selected = not remove and key in entry.data[CONF_MEMBERS]
        takeover = selected and entry.data[TAKE_OVER]
        if takeover:
            current = registry.async_get(raw)
            if current and current.id != record["source"]:
                raise ConfigEntryError(f"Another entity now owns {raw}")
            keep[key] = record
            if source and source.entity_id == key:
                registry.async_update_entity(key, new_entity_id=raw)
                # Let HA move the live entity's state before reusing its ID.
                await asyncio.sleep(0)
            if (
                wrapper
                and wrapper == record["wrapper"]
                and wrapper != key
                and not registry.async_get(key)
            ):
                registry.async_update_entity(wrapper, new_entity_id=key)
            continue

        if wrapper == key:
            if selected:
                target = record["wrapper"] or key + "_lightflow"
                if registry.async_get(target) or not hass.states.async_available(
                    target
                ):
                    target = registry.async_generate_entity_id(
                        "light", key.split(".", 1)[1] + "_lightflow"
                    )
                registry.async_update_entity(wrapper, new_entity_id=target)
            else:
                registry.async_remove(wrapper)
            await asyncio.sleep(0)
        if source and source.entity_id == raw:
            if registry.async_get(key) or not hass.states.async_available(key):
                _LOGGER.warning("Cannot restore %s because %s is occupied", raw, key)
                if selected:
                    keep[key] = record
                continue
            registry.async_update_entity(raw, new_entity_id=key)
            await asyncio.sleep(0)
    return keep
