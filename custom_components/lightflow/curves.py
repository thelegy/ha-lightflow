"""Named unit-square cubic Bézier functions shared by the hub's wrappers."""

from pathlib import Path
from uuid import uuid4

import probatio
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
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
    if not 1 <= len(segments) <= 16:
        return False
    for segment in segments:
        if len(segment) != 6 or not all(
            type(v) in (int, float) and 0 <= v <= 1 for v in segment
        ):
            return False
        ax, _, bx, _, end, height = segment
        if end <= start or not (start <= ax <= end and start <= bx <= end):
            return False
        start = end
    return start == height == 1


async def async_setup_curves(hass: HomeAssistant) -> None:
    store = Store(hass, 1, CURVES)
    library = hass.data[CURVES] = await store.async_load() or {}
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
        hub = next(
            (
                e
                for e in hass.config_entries.async_entries(DOMAIN)
                if e.unique_id == HUB
            ),
            None,
        )
        bindings = {k: hub.data.get(k, LINEAR) for k in FIELDS} if hub else {}
        key = msg.get("key")

        def error(reason):
            connection.send_error(msg["id"], "invalid_curve", reason)

        if key is not None and (
            key not in library or library[key]["revision"] != msg.get("revision")
        ):
            return error("Curve changed elsewhere. Reload the panel.")
        if msg.get("delete"):
            if not key or key in bindings.values():
                return error("Change the hub selection before deleting this curve.")
            del library[key]
        elif "segments" in msg:
            name = msg.get("name", "").strip()
            if not 1 <= len(name) <= 64 or not valid(msg["segments"]):
                return error("Enter a name and a valid curve.")
            if name.casefold() == LINEAR or any(
                k != key and c["name"].casefold() == name.casefold()
                for k, c in library.items()
            ):
                return error("Choose a different name. This one is in use.")
            changed = key and library[key]["segments"] != msg["segments"]
            key = key or uuid4().hex
            library[key] = {
                "name": name,
                "segments": msg["segments"],
                "revision": uuid4().hex,
            }
            if changed:
                async_dispatcher_send(hass, CURVES, key)
        if msg.get("delete") or "segments" in msg:
            store.async_delay_save(lambda: library, 1)
        connection.send_result(
            msg["id"], {"curves": library, "bindings": bindings, "key": key}
        )

    websocket_api.async_register_command(hass, handle)
