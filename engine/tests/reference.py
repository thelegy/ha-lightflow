"""Produce fresh oracle traces from the installed Python implementation."""

import asyncio
import json
from dataclasses import asdict
from datetime import timedelta
from math import isfinite
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.components.light import LightEntityFeature
from homeassistant.core import Context, State

from custom_components.lightflow import controller as planning
from custom_components.lightflow.animations.library import LIBRARY, PRESETS
from custom_components.lightflow.animations.model import Cue, decode
from custom_components.lightflow.animations.playback import Playback
from custom_components.lightflow.animations.runtime import Runtime
from custom_components.lightflow.curves import CURVES, evaluate
from custom_components.lightflow.engine import XY, Layout, Track
from custom_components.lightflow.light import LightflowLight
from custom_components.lightflow.output import adjust_color, as_xy


def color(value):
    if isinstance(value, dict):
        return XY(**value)
    if isinstance(value, list):
        return tuple(value)
    return value


def physical(m):
    modes = []
    attrs = {"supported_features": 0}
    if m["kind"] == "fade":
        attrs["supported_features"] = LightEntityFeature.TRANSITION
    if "kelvin" in m:
        modes.append("color_temp")
        attrs["min_color_temp_kelvin"], attrs["max_color_temp_kelvin"] = m["kelvin"]
    if m.get("chromatic"):
        modes.append("hs")
    default = "onoff" if m["kind"] == "binary" else "brightness"
    attrs["supported_color_modes"] = modes or [default]
    if "brightness" in m:
        attrs["brightness"] = m["brightness"]
    if "color" in m:
        key = "hs_color" if isinstance(m["color"], list) else "color_temp_kelvin"
        attrs[key] = m["color"]
    return State(m["id"], "on" if m["on"] else "off", attrs)


@patch.object(planning, "get_astral_observer", lambda _: None)
@patch.object(planning, "dt_util", SimpleNamespace())
@patch.object(planning, "elevation", None)
async def trace(config, events):
    """Use real light methods, controller, lamp and playback with inert I/O."""
    members = config["members"]
    states = {m["id"]: physical(m) for m in members}
    library = SimpleNamespace(effects={}, runtime=None)
    hass = library.hass = SimpleNamespace(
        data={
            LIBRARY: library,
            CURVES: {
                name: {"segments": config.get(name, [])}
                for name in ("daylightCurve", "dimmingCurve")
            },
        },
        states=SimpleNamespace(
            get=states.get, is_state=lambda key, value: states[key].state == value
        ),
        loop=SimpleNamespace(
            time=lambda: now,
            call_at=lambda *_: SimpleNamespace(cancel=lambda: None),
        ),
        async_create_task=lambda coro, **_: asyncio.create_task(coro),
    )
    light = LightflowLight(
        hass,
        "demo",
        "demo",
        {
            "members": list(states),
            "mappings": {m["id"]: m.get("mapping", {}) for m in members},
            "circadian": config.get("circadian", True),
            "dim_to_warm": config.get("dimToWarm", config.get("circadian", True)),
            "daylight_curve": "daylightCurve",
            "dimming_curve": "dimmingCurve",
            "join_time": config.get("joinTime", 0.5),
            "fade_limit": config.get("fadeLimit", 60),
            "default_transition": config.get("defaultTransition", 1),
        },
    )
    light.hass = hass
    light.async_write_ha_state = lambda: None
    controller = light.controller
    lamp = controller.lamp

    async def send(member, brightness, tint, duration, context):
        commands.append(
            {
                "id": member,
                "brightness": brightness,
                "color": tint,
                "duration": duration,
            }
        )

    controller.send = send
    if "sun" in config:
        (start, a), (end, b) = config["sun"]
        sun = states["sun.sun"] = State("sun.sun", "above_horizon", {"elevation": a})
        planning.dt_util.utcnow = lambda: (
            sun.last_updated + timedelta(seconds=now - start)
        )
        planning.elevation = lambda _, at: (
            a + (b - a) * (at - sun.last_updated).total_seconds() / (end - start)
        )

    result = []
    for now, event in events:
        commands = []
        kind = event["type"]
        context = light._context = Context()
        if kind in ("refresh", "tick"):
            await controller.async_refresh(timed=kind == "tick")
        elif kind == "restore":
            lamp.restore(event["preferences"], adaptive=controller.adaptive)
            controller.managed = True
            await controller.async_refresh()
        elif kind == "manual":
            args = {}
            if "level" in event:
                args["brightness"] = 255 * event["level"]
            if "color" in event:
                tint = color(event["color"])
                field = "color_temp_kelvin" if isinstance(tint, int) else "hs_color"
                args[field] = tint
            if "transition" in event:
                args["transition"] = event["transition"]
            if event.get("stopScene"):
                args["effect"] = "off"
            await light.async_turn_on(**args)
        elif kind in ("scene", "cues"):
            if kind == "scene":
                key = event.get("key", "scene")
                mapping = None
                if "mapping" in event:
                    mapping = (Layout(["m"], {"m": event["mapping"]}), "m")
                playback = Playback(library, {controller: mapping}, event.get("key"), 1)
                playback.start_time = 0
                playback.active = {controller}
                playback.targets = [controller]
                playback.starts = {mapping[0]: event["initialLevel"]} if mapping else {}
                controller.managed = True
                lamp.start_animation(
                    key,
                    lambda: None,
                    event["effect"],
                    0,
                    keep_manual=not playback.dashboard and lamp.manual_target == 0,
                )
            for cue in event["cues"]:
                playback.queue.append(
                    Cue(
                        cue["at"],
                        -1,
                        cue.get("level"),
                        color(cue.get("color")),
                        cue["duration"],
                    )
                )
            await playback._dispatch(
                initial=kind == "scene",
                context=context,
                join=event.get("effect") in ("breathe", "spectrum"),
            )
        else:
            data = {k: v for k, v in event.items() if k != "type"}
            if "level" in data:
                data["brightness_pct"] = data.pop("level") * 100
            if "color" in data:
                data["color_temp_kelvin"] = data.pop("color")
            if kind == "pulse":
                kind = "play"
                data["preset"] = "warm_double_pulse"
            await light.async_action(
                SimpleNamespace(service=kind, data=data, context=context), now
            )
        frame = asdict(controller.frame)
        frame["colorOwner"] = frame.pop("color_owner")
        if not isfinite(frame["wake"]):
            frame["wake"] = None
        wake = controller.next_wake
        result.append(
            {
                "frame": frame,
                "brightness": light.brightness,
                "commands": sorted(commands, key=lambda x: x["id"]),
                "wake": wake if isfinite(wake) else None,
                "followingSun": controller.following_sun,
            }
        )
    return [config, events, result]


async def spectrum():
    """Get the actual preset's cues from a separate guest, including simultaneous ones."""
    runtime = Runtime(
        SimpleNamespace(
            async_add_executor_job=asyncio.to_thread,
            bus=SimpleNamespace(async_listen_once=lambda *_: None),
        )
    )
    try:
        until = 120_000_000
        batch = await runtime.request(
            "test",
            source=PRESETS.read_text(),
            animation="spectrum",
            members=1,
            until=until,
        )
        cues, _ = decode(batch, 1, -1, until, 1)
    finally:
        await runtime.close(None)
    batches = {}
    for cue in cues:
        item = {"at": cue.time, "duration": cue.duration}
        if cue.level is not None:
            item["level"] = cue.level
        if cue.color is not None:
            item["color"] = cue.color
        batches.setdefault(cue.time, []).append(item)
    return [
        (0, {"type": "scene", "effect": "spectrum", "cues": batches.pop(0)}),
        (0.5, TICK),
        *[
            (at, {"type": "cues", "key": "scene", "cues": batch})
            for at, batch in batches.items()
        ],
    ]


TICK = {"type": "tick"}
BASE = (0, {"type": "refresh"})
DESK = {
    "id": "light.desk",
    "kind": "fade",
    "on": False,
    "kelvin": [2000, 6500],
    "chromatic": True,
}
MIXED = [
    DESK,
    {
        "id": "light.fixed",
        "kind": "dimmer",
        "on": False,
        "kelvin": [2700, 5000],
        "mapping": {"end": 80, "maximum": 80},
    },
    {"id": "switch.relay", "kind": "binary", "on": False, "mapping": {"threshold": 60}},
]
CURVE = [[0.02, 0.25, 0.25, 0.7, 0.4, 0.8], [0.7, 0.82, 0.9, 0.95, 1, 1]]


def event(at, kind, **fields):
    return at, {"type": kind, **fields}


async def traces():
    single = {"members": [DESK], "circadian": False}
    yield (
        "restore a steady lamp",
        await trace(
            single,
            [
                event(
                    0,
                    "restore",
                    preferences={
                        "lastLevel": 1,
                        "base": {"level": 0.6, "color": 4000},
                        "blackouts": [],
                    },
                    cues=[],
                )
            ],
        ),
    )
    yield ("real spectrum cues", await trace(single, [BASE, *await spectrum()]))
    yield (
        "held level at expiry with inherited hue",
        await trace(
            single,
            [
                BASE,
                event(
                    0,
                    "scene",
                    effect="spectrum",
                    key="show",
                    cues=[
                        {"at": 0, "level": 0.4, "color": [350, 50], "duration": 0},
                        {"at": 0, "color": [10, 100], "duration": 10},
                    ],
                ),
                event(0, "request", key="hall", level=0.9, ttl=5),
                (0.5, TICK),
                (5, TICK),
                event(6, "request", key="quiet", level=0),
                event(7, "request", key="reading", source="manual", color=3300),
                event(8, "release", key="quiet"),
            ],
        ),
    )
    yield (
        "rounded threshold and default motion expiry",
        await trace(
            {"members": [dict(MIXED[-1], mapping={"threshold": 30})]},
            [
                BASE,
                event(0, "manual", level=76 / 255, transition=10),
                (10, TICK),
                event(11, "manual", level=75 / 255, transition=0),
                event(12, "release", key="manual"),
                event(13, "request", key="pir", level=0.3),
                (103, TICK),
            ],
        ),
    )
    breathe = {
        "type": "scene",
        "effect": "breathe",
        "key": "evening",
        "cues": [
            {"at": 0, "level": 0.2, "duration": 0},
            {"at": 0, "level": 0.8, "duration": 30},
        ],
    }
    for join in (0, 0.5):
        yield (
            f"interrupt and return ({join}s)",
            await trace(
                {"members": MIXED, "joinTime": join, "circadian": False},
                [
                    BASE,
                    (0, breathe),
                    (0.5, TICK),
                    event(18, "request", key="pir", level=0.9, ttl=7),
                    event(19, "inhibit", key="movie", sources=["motion"]),
                    event(20, "release", key="movie"),
                    event(24, "pulse", key="bell"),
                    (24.4, TICK),
                    (24.8, TICK),
                    (25.2, TICK),
                    (25.6, TICK),
                    (26, TICK),
                    (26.5, TICK),
                    event(27, "manual", stopScene=True),
                ],
            ),
        )
    yield (
        "independent owners and masked renewals",
        await trace(
            single,
            [
                BASE,
                event(0, "request", key="a", level=0.4, ttl=5),
                event(1, "request", key="b", level=0.3, ttl=9),
                event(2, "request", key="a", level=1, color=4900, ttl=9),
                event(3, "inhibit", key="x", sources=["motion", "notification"]),
                event(4, "inhibit", key="y", sources=["motion"]),
                event(5, "release", key="x"),
                event(6, "pulse", key="bell", wake=True),
                event(7, "request", key="sleep", source="blackout", ttl=3),
                event(8, "release", key="y"),
                (10, TICK),
                (11, TICK),
            ],
        ),
    )
    yield (
        "adoption, duration cap, stagger and retiming",
        await trace(
            {
                "members": [
                    dict(
                        DESK,
                        on=True,
                        brightness=65,
                        color=4000,
                        mapping={"end": 50, "maximum": 80, "points": [[25, 30]]},
                    ),
                    dict(DESK, id="light.two", mapping={"start": 50}),
                    *MIXED[1:],
                ],
                "fadeLimit": 3,
                "circadian": False,
            },
            [
                BASE,
                event(0, "manual", color=3300),
                event(1, "manual", level=1, transition=10),
                (4, TICK),
                event(5, "manual", color=3700, transition=4),
                (7, TICK),
                (9, TICK),
                event(10, "manual", level=0, transition=10),
                (13, TICK),
                (14, TICK),
                (15, TICK),
                (17.5, TICK),
                event(18, "manual", level=0, transition=0),
            ],
        ),
    )
    yield (
        "manual during pulse and held steady target",
        await trace(
            {"members": MIXED},
            [
                BASE,
                event(0, "manual", level=0.2, color=[30, 80], transition=0),
                event(1, "pulse", key="bell"),
                event(1.4, "manual", level=1, transition=10),
                event(
                    2,
                    "scene",
                    effect="breathe",
                    key="show",
                    cues=[
                        {"at": 2, "level": 0.2, "duration": 0},
                        {"at": 2, "level": 0.8, "duration": 30},
                    ],
                ),
                (3, TICK),
                (3.5, TICK),
                (6.4, TICK),
                (12, TICK),
                event(13, "manual", level=0, transition=0),
                event(14, "pulse", key="skip"),
                event(15, "pulse", key="wake", wake=True),
                event(15.4, "manual", level=0),
                event(17, "manual"),
            ],
        ),
    )
    yield (
        "projected fades under an override and late color cues",
        await trace(
            dict(single, fadeLimit=4),
            [
                BASE,
                event(
                    0,
                    "scene",
                    effect="custom/day",
                    key="show",
                    mapping={"start": 50},
                    initialLevel=0,
                    cues=[
                        {"at": 0, "color": 2000, "duration": 0},
                        {"at": 0, "level": 1, "duration": 10},
                    ],
                ),
                (0.05, TICK),
                event(
                    1,
                    "cues",
                    key="show",
                    cues=[{"at": 1, "color": 6000, "duration": 10}],
                ),
                event(
                    2, "cues", key="show", cues=[{"at": 2, "level": 1, "duration": 4}]
                ),
                event(3.5, "pulse", key="bell", wake=True),
                (5.5, TICK),
                (6, TICK),
                event(
                    12,
                    "cues",
                    key="show",
                    cues=[
                        {"at": 10, "color": [350, 50], "duration": 5},
                        {"at": 11, "level": 0.75, "duration": 2},
                        {"at": 11.5, "color": {"x": 0.2, "y": 0.3}, "duration": 6},
                    ],
                ),
                (13, TICK),
                (17.5, TICK),
            ],
        ),
    )
    yield (
        "forecast, custom curves, renewal and expiry",
        await trace(
            {
                "members": MIXED,
                "sun": [[0, 12], [1000, 15]],
                "fadeLimit": 600,
                "daylightCurve": CURVE,
                "dimmingCurve": CURVE,
            },
            [
                BASE,
                event(0, "manual", level=1, transition=0),
                (0.1, TICK),
                event(20, "request", key="hidden", level=0.5),
                (300.1, TICK),
                event(301, "request", key="manual", source="manual", level=0.6, ttl=45),
                (302, TICK),
                (346, TICK),
            ],
        ),
    )


def tracks():
    for points in [
        [(0, 0.2), (0.4, 1), (0.8, 0.2)],
        [(0, (350, 50)), (10, (10, 100)), (20, (350, 50))],
    ]:
        for loop in (False, True):
            track = Track(100000.1, points, loop)
            for offset in (-1, 0, 0.4, 0.8, 5, 10, 15, 20, 40, 1000.4):
                at = track.start + offset
                value, wake = track.sample(at)
                yield [asdict(track), at, value, wake if isfinite(wake) else None]


async def main():
    colors = [
        1500,
        2000,
        2700,
        4000,
        5000,
        9000,
        (0, 100),
        (300, 50),
        (225, 85),
        (180, 0),
        (359, 99),
        XY(0.1, 0.2),
        XY(0.3915, 0.34925),  # RGB (255,214,191) gives a hue of exactly 21.5625.
        XY(0.5, 0.49),
        XY(0.2, 1e-12),
    ]
    shifts = [
        [c, d, b, adjust_color(c, d, b)]
        for c in colors
        for d in (0, 0.15, 0.5, 1)
        for b in (0, 0.2, 0.5, 1)
    ]
    print(
        json.dumps(
            {
                "traces": {name: data async for name, data in traces()},
                "tracks": list(tracks()),
                "shifts": shifts,
                "xy": [[c, as_xy(c)] for c in colors],
                "curve": CURVE,
                "samples": [evaluate(CURVE, i / 100) for i in range(101)],
            },
            default=asdict,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
