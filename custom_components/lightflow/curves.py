"""Named unit-square cubic Bézier functions shared by the hub's wrappers."""

import json
from pathlib import Path
from uuid import uuid4

import probatio
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN, HUB

CURVES = "lightflow.curves"
FIELDS = ("daylight_curve", "dimming_curve")
LINEAR = "linear"


def evaluate(segments: list[list[float]], value: float) -> float:
    """Invert x(t) on the containing segment, then sample y at that t."""

    def cubic(a, b, c, d, t):
        u = 1 - t
        return u**3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t**3 * d

    if not segments or value <= 0 or value >= 1:
        return value
    x = y = 0
    for ax, ay, bx, by, end, height in segments:
        if value == end:
            return height
        if value < end:
            lo, hi = 0.0, 1.0
            for _ in range(32):
                t = (lo + hi) / 2
                pos = cubic(x, ax, bx, end, t)
                if pos == value:
                    break
                if pos < value:
                    lo = t
                else:
                    hi = t
            return cubic(y, ay, by, height, t)
        x, y = end, height
    return value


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
    return data["advanced"]["yaml"]["curves"]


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


async def async_load_curves(hass, entry):
    """Import the old store once. Keep the original file for rollback."""
    if "advanced" not in entry.data:
        old = await Store(hass, 1, CURVES).async_load() or {}
        curves = {
            key: {"name": c["name"], "segments": c["segments"]}
            for key, c in old.items()
        }
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "advanced": advanced(curves)}
        )
    hass.data[CURVES] = library(entry.data)


def _revision(curve):
    return json.dumps(curve, sort_keys=True)


async def async_setup_curves(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components:
        return

    url = "/lightflow-static/panel.js"
    icon_url = "/lightflow-static/icon.js"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(url, str(Path(__file__).with_name("panel.js")), False),
            StaticPathConfig(icon_url, str(Path(__file__).with_name("icon.js")), False),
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
        curves = dict(library(hub.data)) if hub and "advanced" in hub.data else {}
        bindings = {k: hub.data.get(k, LINEAR) for k in FIELDS} if hub else {}
        key = msg.get("key")

        def error(reason):
            connection.send_error(msg["id"], "invalid_curve", reason)

        writing = msg.get("delete") or "segments" in msg
        if writing and (not hub or "advanced" not in hub.data):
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
