"""HA validates targets and supplies the same start time to every selected lamp."""

import asyncio
from math import isfinite
from typing import Any

import probatio
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from homeassistant.helpers.typing import VolDictType, VolSchemaType

from .animations.playback import Playback
from .animations.runtime import Runtime
from .const import DOMAIN, PULSE, SCENES
from .light import CompositeLight, LightflowLight
from .output import can_fade


def _validate_request(data: dict[str, Any]) -> dict[str, Any]:
    """Only blackout can make a request without a brightness or color."""
    if data["source"] != "blackout" and data.keys().isdisjoint(
        {"brightness_pct", "color_temp_kelvin"}
    ):
        raise probatio.Invalid(
            "Set a brightness or color temperature, or request blackout"
        )
    if "ttl" in data and not isfinite(data["ttl"]):
        raise probatio.Invalid("The request duration must be finite")
    return data


_KEY = probatio.All(cv.string, probatio.Strip, probatio.Length(min=1))
_SCHEMAS: dict[str, VolDictType | VolSchemaType] = {
    "request": probatio.All(
        cv.make_entity_service_schema(
            {
                probatio.Required("key"): _KEY,
                probatio.Optional("source", default="motion"): probatio.In(
                    ("motion", "manual", "blackout")
                ),
                probatio.Optional("brightness_pct"): probatio.All(
                    probatio.Coerce(float), probatio.Percentage()
                ),
                probatio.Optional("color_temp_kelvin"): probatio.All(
                    probatio.Coerce(int), probatio.Range(min=1000, max=10000)
                ),
                probatio.Optional("ttl"): probatio.All(
                    probatio.Coerce(float), probatio.Positive()
                ),
            }
        ),
        _validate_request,
    ),
    "inhibit": {
        probatio.Required("key"): _KEY,
        probatio.Required("sources"): probatio.All(
            cv.ensure_list,
            [probatio.In(("motion", "scene", "notification"))],
            probatio.Length(min=1),
        ),
    },
    "release": {probatio.Required("key"): _KEY},
    "animate": {
        probatio.Required("key"): _KEY,
        probatio.Required("collection"): probatio.All(
            cv.string, probatio.Match(r"^[A-Za-z0-9_-]{1,80}\Z")
        ),
        probatio.Required("animation"): probatio.All(_KEY, probatio.Length(max=128)),
        probatio.Optional("speed", default=1): probatio.All(
            probatio.Coerce(float), probatio.Range(min=0.1, max=10)
        ),
    },
    "play": {
        probatio.Required("key"): _KEY,
        probatio.Required("preset"): probatio.In((*SCENES, PULSE)),
        probatio.Optional("wake", default=False): cv.boolean,
    },
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register actions once, with HA's native entity and area targeting."""

    runtime = Runtime(hass)

    async def async_handle_action(
        entities: list[LightflowLight | CompositeLight], call: ServiceCall
    ) -> None:
        if call.service == "animate":
            selection = {}
            for entity in sorted(entities, key=lambda e: e.entity_id):
                if isinstance(entity, CompositeLight):
                    for member, wrapper in entity.wrappers.items():
                        if wrapper.hass and can_fade(
                            hass, wrapper.controller.members[0]
                        ):
                            mapping = (
                                (entity.layout, member) if entity.mappings else None
                            )
                            selection.setdefault(wrapper.controller, mapping)
                elif any(can_fade(hass, m) for m in entity.controller.members):
                    selection.setdefault(entity.controller, None)
            data = call.data
            playback = Playback(runtime, selection, data["key"], data["speed"])
            await playback.start(data["collection"], data["animation"])
            return

        now = hass.loop.time()
        targets = set()
        for entity in entities:
            if isinstance(entity, CompositeLight):
                targets.update(
                    w
                    for w in entity.wrappers.values()
                    if w.hass
                    and (w.available or call.service == "release")
                    and w.entity_id
                )
            else:
                targets.add(entity)
        await asyncio.gather(*(entity.async_action(call, now) for entity in targets))

    for name, schema in _SCHEMAS.items():
        service.async_register_batched_platform_entity_service(
            hass,
            DOMAIN,
            name,
            entity_domain=LIGHT_DOMAIN,
            schema=schema,
            func=async_handle_action,
        )
