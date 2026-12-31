"""Steady Home Assistant input for one virtual lamp."""

from dataclasses import dataclass, field, replace
from typing import TypedDict

from .output import Color


class Target(TypedDict, total=False):
    level: float
    color: Color


def _target(data) -> Target:
    return {k: data[k] for k in ("level", "color") if data.get(k) is not None}


@dataclass(frozen=True)
class Controls:
    """Zero means explicit off. Missing channels inherit the adopted baseline."""

    base: Target = field(default_factory=lambda: {"level": 0})
    manual: Target = field(default_factory=dict)
    last_level: float = 1

    @classmethod
    def restore(cls, saved, adaptive):
        base = _target(saved.get("base") or {})
        if adaptive:
            base.pop("color", None)
        # Older versions moved the previous selection into "steady" during
        # playback. Only channels edited since then override the resumed scene.
        manual = _target(saved.get("manual") or {})
        overrides = (saved.get("scene") or {}).get("overrides", list(manual))
        target = {**_target(saved.get("steady") or {}), **manual}
        return cls(base, target, saved.get("last_level", 1)), overrides

    def snapshot(self):
        data = {"base": self.base, "last_level": self.last_level}
        if self.manual:
            data["manual"] = self.manual
        return data

    def adopt(self, base):
        level = self.manual.get("level", base.get("level"))
        return replace(self, base=base, last_level=level or self.last_level)

    def recall_level(self):
        """Commit a color turn-on when arbitration found no underlying power."""
        return replace(self, manual={**self.manual, "level": self.last_level})

    def edit(self, event, state, at):
        """Stage a replacement and describe the channels to transition."""
        if event["type"] == "scene":
            # From off the scene uses the remembered brightness. Only an
            # explicit brightness alongside the effect changes the selection.
            event = {**event, "lastLevel": self.last_level}
            if (level := event.pop("level", None)) is None:
                return self, event
            target = {**self.manual, "level": level}
            return replace(self, manual=target, last_level=level), {
                **event,
                "manual": target,
            }
        if event["type"] != "manual":
            if event.get("key") != "manual":
                return self, event
            # The reserved key replaces the dashboard request. A timed lease
            # lives only in the engine and expires back to the baseline.
            durable = event["type"] == "request" and "ttl" not in event
            return replace(self, manual=_target(event) if durable else {}), event

        change = _target(event)
        if not change and event.get("stopScene"):
            return self, event
        if not change:
            event = {**event, "resumeScene": True}
            change["level"] = self.last_level
        previous = self.manual
        if not previous and state:
            # An edit replaces the reserved manual lease. Carry forward its
            # untouched channel from the request, never from a rendered frame.
            for request in state["intent"]["requests"]:
                if request["key"] == "manual" and request.get("until", at) > at:
                    previous = _target(request)
                    break
        target = {**previous, **change}
        updated = replace(
            self, manual=target, last_level=target.get("level") or self.last_level
        )
        timing = {k: v for k, v in event.items() if k not in ("level", "color")}
        return updated, {**timing, "changed": list(change)}
