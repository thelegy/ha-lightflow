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

from .const import DOMAIN, PULSE, SCENES
from .light import CompositeLight, LightflowLight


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
    "play": {
        probatio.Required("key"): _KEY,
        probatio.Required("preset"): probatio.In((*SCENES, PULSE)),
        probatio.Optional("wake", default=False): cv.boolean,
    },
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register actions once, with HA's native entity and area targeting."""

    async def async_handle_action(
        entities: list[LightflowLight | CompositeLight], call: ServiceCall
    ) -> None:
        now = hass.loop.time()
        targets = set()
        for entity in entities:
            if isinstance(entity, CompositeLight):
                targets.update(
                    w
                    for w in entity.wrappers.values()
                    if w.hass and w.available and w.entity_id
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
