"""Requests, presets and durable preferences for one virtual lamp."""

from dataclasses import replace
from math import inf
from typing import Any

from .const import PULSE, SCENES
from .engine import Color, Demand, Track, resolve


def _target(demand: Demand) -> float | None:
    """A dashboard fade remembers the requested level even before it finishes."""
    level = demand.level
    return level.points[-1][1] if isinstance(level, Track) else level


def _fade(
    now: float, start: float, end: float, duration: float
) -> float | Track[float]:
    if duration > 0 and start != end:
        return Track(now, ((0, start), (duration, end)), loop=False)
    return end


class Lamp:
    """Ordered requests for one lamp. All times except wall_time are monotonic."""

    def __init__(self) -> None:
        self.requests: dict[str, Demand] = {}
        self.inhibitors: dict[str, set[str]] = {}
        self.last_level = 1.0
        self.scene: str | None = None
        self.scene_key: str | None = None
        self._scene_base: Demand | None = None
        self._steady_level: float | Track[float] | None = None

    def active(self, now: float) -> list[Demand]:
        """Inhibited leases continue to age in the underlying registry."""
        for key in [k for k, d in self.requests.items() if now >= d.until]:
            del self.requests[key]
        masked = {s for sources in self.inhibitors.values() for s in sources}
        return [d for d in self.requests.values() if d.source not in masked]

    def steady(self, active: list[Demand]) -> list[Demand]:
        """Ignore animations on members without native transitions."""
        steady = [
            replace(d, level=self._steady_level)
            if d.key == "manual" and self._steady_level is not None
            else d
            for d in active
            if d.source not in ("scene", "notification")
        ]
        if self._scene_base:
            steady.append(self._scene_base)
        return steady

    def adopt(self, level: float, color: Color | None) -> None:
        self.requests["base"] = Demand("base", "base", level, color)
        if level:
            self.last_level = level

    def remember_color(self, color: Color) -> None:
        """An off bulb often reveals its saved white only after turning on."""
        if (base := self.requests.get("base")) and base.color is None:
            self.requests["base"] = replace(base, color=color)

    @property
    def manual_target(self) -> float | None:
        """Dashboard commands refer to the destination throughout a manual fade."""
        manual = self.requests.get("manual")
        return _target(manual) if manual else None

    def _release(self, key: str) -> None:
        self.requests.pop(key, None)
        self.inhibitors.pop(key, None)
        if key == "manual":
            self._steady_level = None
        if key == self.scene_key:
            self.scene = self.scene_key = None
            self._scene_base = None

    def _start_scene(
        self, key: str, preset: str, start: float, *, keep_manual: bool = False
    ) -> None:
        # Hold the last dashboard target at base priority so motion can override it.
        held = self._scene_base
        if not keep_manual and (manual := self.requests.get("manual")):
            if manual.until == inf:
                manual_level = (
                    self._steady_level
                    if self._steady_level is not None
                    else manual.level
                )
                held = Demand(
                    "scene",
                    "base",
                    held.level if held and manual_level is None else manual_level,
                    held.color if held and manual.color is None else manual.color,
                )
            self._release("manual")
        if self.scene_key and self.scene_key != key:
            self._release(self.scene_key)
        self._release(key)
        self._scene_base = held
        self.scene_key, self.scene = key, preset
        level = Track(start, ((0, 0.2), (30, 0.8), (60, 0.2)))
        color = None
        if preset == "spectrum":
            color = Track(
                start, ((0, (0, 90)), (20, (120, 90)), (40, (240, 90)), (60, (0, 90)))
            )
        self.requests[key] = Demand(key, "scene", level, color)

    def manual(
        self,
        now: float,
        level: float | None = None,
        color: Color | None = None,
        effect: str | None = None,
        transition: float = 0,
    ) -> float | None:
        """Apply a dashboard edit and return the duration for the next command."""
        if effect in SCENES:
            self._start_scene("scene", effect, now)
            return None
        active = self.active(now)
        # A pulse must not become a permanent level when stopping a scene.
        current = resolve(now, (d for d in active if d.source != "notification")).level
        steady = resolve(now, self.steady(active)).level if transition else None
        previous = self.requests.get("manual")
        if effect == "off" and self.scene_key:
            self._release(self.scene_key)
            if level is None:
                level = current
        if level is None and color is None and self.scene:
            self._release("manual")
            return transition
        intended = self.manual_target
        if level is None and (
            color is None or (current if intended is None else intended) == 0
        ):
            level = self.last_level
        if level == 0:
            for key in [
                k for k, d in self.requests.items() if d.source == "notification"
            ]:
                self._release(key)
        elif level:
            self.last_level = level

        target = previous.level if previous else None
        steady_level = self._steady_level
        if level is not None:
            target, steady_level = level, None
            if steady is not None:
                start = resolve(now, active).level
                target = _fade(now, start, level, transition)
                if steady != start:
                    steady_level = _fade(now, steady, level, transition)
        elif isinstance(target, Track) and not transition:
            # Native brightness and color share a duration. Keep the existing
            # deadline when a color edit arrives at the start of a fade from off.
            transition = max(0.0, target.start + target.duration - now)
        tint = previous.color if previous and color is None else color
        self._release("manual")
        self._steady_level = steady_level
        self.requests["manual"] = Demand("manual", "manual", target, tint)
        return transition

    def apply(self, service: str, now: float, key: str, **data: Any) -> None:
        """Apply one validated automation action. A key names at most one action."""
        source = data.get("source", "motion")
        preset = data.get("preset")
        if key == "base":
            raise ValueError("The lamp's base state is reserved")
        if service == "release":
            self._release(key)
            return
        if key == "manual" and not (service == "request" and source == "manual"):
            raise ValueError("The manual key is reserved for manual requests")
        if key == "scene" and not (service == "play" and preset in SCENES):
            raise ValueError("The scene key is reserved for looping presets")
        active = self.active(now)
        if service == "request":
            level = data["brightness_pct"] / 100 if "brightness_pct" in data else None
            if source == "blackout":
                level = 0
            ttl = data.get("ttl", 90 if source == "motion" else inf)
            previous = self.requests.get(key)
            if previous is None or previous.source != source:
                self._release(key)
            if key == "manual":
                self._steady_level = None
            # Dict replacement renews an existing lease without winning a new tie.
            self.requests[key] = Demand(
                key, source, level, data.get("color_temp_kelvin"), now + ttl
            )
        elif service == "play" and preset == PULSE:
            current = resolve(now, active).level
            if not data.get("wake") and (not current or self.manual_target == 0):
                return
            self._release(key)
            pulse = Track(
                now,
                (
                    (0, current),
                    (0.4, 1),
                    (0.8, 0.25),
                    (1.2, 1),
                    (1.6, 0.25),
                    (2, current),
                ),
                loop=False,
            )
            self.requests[key] = Demand(
                key, "notification", pulse, 2700, now + pulse.duration
            )
        elif service == "play" and preset in SCENES:
            self._start_scene(key, preset, now, keep_manual=self.manual_target == 0)
        elif service == "inhibit":
            self._release(key)
            self.inhibitors[key] = set(data["sources"]) - {"blackout"}
        else:
            raise ValueError("Unknown action or preset")

    def dump(self, now: float, wall_time: float) -> dict[str, Any]:
        """Save durable targets and a scene epoch, never transient leases."""
        if not self.requests:
            return {}
        data: dict[str, Any] = {"last_level": self.last_level}
        for key in ("base", "manual", "steady"):
            request = self._scene_base if key == "steady" else self.requests.get(key)
            if request and request.until == inf:
                data[key] = {"level": _target(request), "color": request.color}
        data["blackouts"] = [
            d.key
            for d in self.requests.values()
            if d.source == "blackout" and d.until == inf
        ]
        if self.scene_key:
            track = self.requests[self.scene_key].level
            assert isinstance(track, Track)
            data["scene"] = {
                "key": self.scene_key,
                "preset": self.scene,
                "start": wall_time - (now - track.start),
            }
        return data

    def restore(
        self, data: dict[str, Any], now: float, wall_time: float, *, adaptive: bool
    ) -> None:
        """Reconstruct durable requests on this process's monotonic clock."""
        self.last_level = data.get("last_level", 1.0)
        for key in ("base", "manual", "steady"):
            if target := data.get(key):
                # Never use an observed bulb output as the base for a new shift.
                color = None if adaptive and key == "base" else target["color"]
                if isinstance(color, list):
                    color = (color[0], color[1])
                if key == "steady":
                    self._scene_base = Demand("scene", "base", target["level"], color)
                else:
                    self.requests[key] = Demand(key, key, target["level"], color)
        for key in data.get("blackouts", []):
            self.requests[key] = Demand(key, "blackout", 0)
        if scene := data.get("scene"):
            self._start_scene(
                scene["key"],
                scene["preset"],
                now - (wall_time - scene["start"]),
                keep_manual=True,
            )
