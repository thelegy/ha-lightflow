"""Named unit-square cubic Bézier functions shared by the hub's wrappers."""

import json
from pathlib import Path
from uuid import uuid4

import probatio
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback

from .animations.library import LIBRARY, read_collection
from .const import DOMAIN, HUB

CURVES = "lightflow.curves"
FIELDS = ("daylight_curve", "dimming_curve")
LINEAR = "linear"


def valid(segments):
    """Both handles must stay inside their segment's horizontal span."""
    start = 0
    if not isinstance(segments, list) or not 1 <= len(segments) <= 16:
        return False
    for segment in segments:
        if (
            not isinstance(segment, list)
            or len(segment) != 6
            or not all(type(v) in (int, float) and 0 <= v <= 1 for v in segment)
        ):
            return False
        ax, _, bx, _, end, height = segment
        if end <= start or not (start <= ax <= end and start <= bx <= end):
            return False
        start = end
    return start == height == 1


def advanced(curves):
    return {"yaml": {"curves": curves}}


def library(data):
    return data["advanced"]["yaml"]["curves"] if "advanced" in data else {}


def validate_yaml(config):
    if (
        not isinstance(config, dict)
        or set(config) != {"curves"}
        or not isinstance(config["curves"], dict)
    ):
        return "invalid_config"
    names = {LINEAR}
    for key, curve in config["curves"].items():
        if (
            not isinstance(key, str)
            or not key.strip()
            or key == LINEAR
            or not isinstance(curve, dict)
            or set(curve) != {"name", "segments"}
        ):
            return "invalid_config"
        name = curve["name"]
        if (
            not isinstance(name, str)
            or name != name.strip()
            or not 1 <= len(name) <= 64
            or name.casefold() in names
        ):
            return "invalid_name"
        names.add(name.casefold())
        if not valid(curve["segments"]):
            return "invalid_segments"
    return None


def _revision(curve):
    return json.dumps(curve, sort_keys=True)


async def async_setup_curves(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components:
        return

    url = "/lightflow-static/panel.js"
    icon_url = "/lightflow-static/icon.js"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(icon_url, str(Path(__file__).with_name("icon.js")), False),
            StaticPathConfig(
                "/lightflow-static", str(Path(__file__).with_name("dist")), False
            ),
        ]
    )
    frontend.add_extra_js_url(hass, icon_url)
    await panel_custom.async_register_panel(
        hass,
        DOMAIN,
        "lightflow-panel",
        sidebar_title="Lightflow",
        sidebar_icon="lightflow:logo",
        module_url=url,
        require_admin=True,
    )

    @websocket_api.require_admin
    @websocket_api.websocket_command(
        {
            probatio.Required("type"): "lightflow/curves",
            probatio.Optional("key"): str,
            probatio.Optional("revision"): str,
            probatio.Optional("name"): str,
            probatio.Optional("segments"): [list],
            probatio.Optional("delete"): bool,
        }
    )
    @callback
    def handle(hass, connection, msg):
        hub = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, HUB)
        curves = dict(library(hub.data)) if hub else {}
        bindings = {k: hub.data.get(k, LINEAR) for k in FIELDS} if hub else {}
        key = msg.get("key")

        def error(reason):
            connection.send_error(msg["id"], "invalid_curve", reason)

        writing = msg.get("delete") or "segments" in msg
        if writing and not hub:
            return error("Set up the Lightflow hub first.")
        if key is not None and (
            key not in curves or _revision(curves[key]) != msg.get("revision")
        ):
            return error("Curve changed elsewhere. Reload the panel.")
        if msg.get("delete"):
            if not key or key in bindings.values():
                return error("Change the hub selection before deleting this curve.")
            del curves[key]
        elif "segments" in msg:
            key = key or uuid4().hex
            curves[key] = {
                "name": msg.get("name", "").strip(),
                "segments": msg["segments"],
            }
            if reason := validate_yaml({"curves": curves}):
                if reason == "invalid_name":
                    return error(
                        "Choose a unique name of 1–64 characters other than Linear."
                    )
                return error("Enter a valid curve.")
        if writing:
            hass.config_entries.async_update_entry(
                hub, data={**hub.data, "advanced": advanced(curves)}
            )
        result = {k: {**c, "revision": _revision(c)} for k, c in curves.items()}
        connection.send_result(
            msg["id"], {"curves": result, "bindings": bindings, "key": key}
        )

    websocket_api.async_register_command(hass, handle)
    websocket_api.async_register_command(hass, animations)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "lightflow/animations",
        probatio.Optional("effect"): str,
    }
)
@websocket_api.async_response
async def animations(hass, connection, msg):
    library = hass.data[LIBRARY]
    if "effect" not in msg:
        connection.send_result(msg["id"], list(library.effects))
        return
    # Resolve only known effects. Collection source never enters the static tree.
    try:
        collection, animation = library.effects[msg["effect"]]
        source = await hass.async_add_executor_job(
            read_collection, library.directory / f"{collection}.ts"
        )
    except (KeyError, OSError, ValueError):
        connection.send_error(msg["id"], "unavailable", "Animation unavailable")
        return
    connection.send_result(msg["id"], {"source": source, "id": animation})
