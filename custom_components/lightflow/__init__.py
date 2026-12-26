"""Lightflow virtual lamps."""

import asyncio
from itertools import accumulate, pairwise
from math import sumprod
from typing import Any

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .animations.library import LIBRARY, Library
from .const import (
    CONF_HIDDEN_MEMBER_IDS,
    CONF_HIDE_MEMBERS,
    CONF_MAPPINGS,
    CONF_MEMBERS,
    CONF_OVERLAP,
    CONF_RAW_NAMES,
    CONF_WEIGHTS,
    DOMAIN,
    HUB,
)
from .curves import CURVES, async_setup_curves, library
from .entity_ids import TRANSFERS, physical_ids, sync_transfers
from .managed import managers
from .names import async_sync_raw_names
from .runtime import ENGINE, Engine
from .services import async_setup_services

PLATFORMS = [Platform.LIGHT]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions once for all lamps."""
    await async_setup_curves(hass)
    hass.data[ENGINE] = Engine(hass)
    hass.data[LIBRARY] = Library(hass)
    hass.data[LIBRARY].setup()
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one independently configured virtual lamp."""
    if entry.unique_id == HUB:
        transfers = await sync_transfers(hass, entry)
        if transfers != entry.data.get(TRANSFERS, {}):
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, TRANSFERS: transfers}
            )
        names = async_sync_raw_names(hass, entry, physical_ids(entry))
        if names != entry.data.get(CONF_RAW_NAMES, {}):
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_RAW_NAMES: names}
            )
        hass.data[CURVES] = library(entry.data)
        entry.async_on_unload(entry.add_update_listener(_hub_listener(entry)))
    registry = er.async_get(hass)
    members = set(physical_ids(entry).values())

    @callback
    def source_changed(event):
        data = event.data
        member = data["entity_id"]
        if member not in members:
            return
        if data["action"] == "create":
            ids = entry.data.get(CONF_HIDDEN_MEMBER_IDS, ())
            source = registry.async_get(member)
            if (
                source
                and source.id not in ids
                and (hidden := async_hide_members(hass, None, [member]))
            ):
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_HIDDEN_MEMBER_IDS: [*ids, *hidden]}
                )
                return  # The hub's update listener reloads it.
        if entry.unique_id == HUB and (
            data["action"] != "update" or "device_id" in data["changes"]
        ):
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, source_changed)
    )
    # Register every wrapper before resuming shared animations. Adding a
    # non-fading member can yield while HA is still setting up the others.
    restoring = hass.data[LIBRARY].restoring
    restoring[entry.entry_id] = {}
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    finally:
        runs = restoring.pop(entry.entry_id)
    await asyncio.gather(*(run.async_restore(group) for group, run in runs.items()))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the lamp and its subscriptions."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


@callback
def async_hide_members(
    hass: HomeAssistant, entry: ConfigEntry | None, members: list[str]
) -> list[str]:
    """Apply a saved selection and return the registry IDs hidden by this lamp."""
    registry = er.async_get(hass)
    previous = entry.data if entry else {}
    hidden = []
    # HA records "integration" without naming the owner. Only undo our own
    # changes, using registry IDs so renaming a bulb won't strand it hidden.
    for uid in previous.get(CONF_HIDDEN_MEMBER_IDS, ()):
        entity = registry.async_get(uid)
        if entity is None:
            continue
        if entity.entity_id in members:
            # Remember a manual unhide if HA later recreates this registry ID.
            hidden.append(uid)
        elif entity.hidden_by is er.RegistryEntryHider.INTEGRATION:
            registry.async_update_entity(entity.entity_id, hidden_by=None)

    # Leave existing members alone if the user made them visible individually.
    retained = physical_ids(entry).values() if entry else ()
    for member in members:
        if member in retained:
            continue
        entity = registry.async_get(member)
        if entity is not None and entity.hidden_by is None:
            registry.async_update_entity(
                member, hidden_by=er.RegistryEntryHider.INTEGRATION
            )
            hidden.append(entity.id)
    return hidden


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Restore member visibility on deletion, leaving ordinary reloads alone."""
    async_sync_raw_names(hass, entry, {})
    async_hide_members(hass, entry, [])
    await sync_transfers(hass, entry, remove=True)
    if entry.unique_id == HUB and "mqtt" in hass.config.components:
        bridges = await managers(hass, entry, {}, lambda: None, remove=True)
        await asyncio.gather(*(manager.cleanup() for manager in bridges.values()))


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Offer the hub once and migrate the old visibility preference."""
    if entry.version > 2:
        return False
    if entry.version == 2 and entry.minor_version >= 3:
        return True

    if (
        entry.version == 1 or entry.minor_version < 2
    ) and not hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, HUB):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_IMPORT}
            )
        )

    data = _migrate_layout(entry) if entry.version == 1 else dict(entry.data)
    if not data.pop(CONF_HIDE_MEMBERS, False) and (
        hidden := async_hide_members(hass, None, data[CONF_MEMBERS])
    ):
        data[CONF_HIDDEN_MEMBER_IDS] = hidden
    hass.config_entries.async_update_entry(entry, data=data, version=2, minor_version=3)
    return True


def _migrate_layout(entry: ConfigEntry) -> dict[str, Any]:
    """Convert v1's ordered, weighted layout to independent brightness curves."""
    data = dict(entry.data)
    members = data[CONF_MEMBERS]
    ratings = data.pop(CONF_WEIGHTS, {})
    overlap = data.pop(CONF_OVERLAP, 0) / 100
    if len(members) > 1 and overlap < 1:
        weights = [ratings.get(m, 1) for m in members]
        edges = list(accumulate(weights, initial=0.0))
        total = edges[-1]
        ramps = [
            (a * (1 - overlap), b * (1 - overlap) + total * overlap)
            for a, b in pairwise(edges)
        ]
        # V1 measured lamp brightness by total rated output. Between any two
        # ramp edges every member is linear in that coordinate, even with overlap.
        curves: dict[str, list[tuple[float, float]]] = {m: [] for m in members}
        for step in sorted({x for ramp in ramps for x in ramp}):
            levels = [100 * min(1.0, max(0.0, (step - a) / (b - a))) for a, b in ramps]
            percent = min(100.0, sumprod(weights, levels) / total)
            for member, (a, b), value in zip(members, ramps, levels, strict=True):
                if a <= step <= b:
                    curves[member].append((percent, value))
        mappings: dict[str, dict[str, Any]] = {}
        for member, curve in curves.items():
            mappings[member] = {
                "start": curve[0][0],
                "end": curve[-1][0],
                "maximum": 100,
            }
            if len(curve) > 2:
                mappings[member]["points"] = curve[1:-1]
        data[CONF_MAPPINGS] = mappings
    return data


def _hub_listener(entry):
    """Keep active fades running when only the curve library changes."""

    def settings(data):
        return {k: v for k, v in data.items() if k != "advanced"}

    def composites(entry):
        # Home Assistant updates subentry objects in place, replacing their data.
        return {key: (sub.title, sub.data) for key, sub in entry.subentries.items()}

    initial = settings(entry.data)
    subentries = composites(entry)

    async def updated(hass, entry):
        if composites(entry) != subentries or settings(entry.data) != initial:
            await hass.config_entries.async_reload(entry.entry_id)
            return
        previous = hass.data[CURVES]
        curves = hass.data[CURVES] = library(entry.data)
        for key, curve in curves.items():
            if previous.get(key, {}).get("segments") != curve["segments"]:
                async_dispatcher_send(hass, CURVES, key)

    return updated
