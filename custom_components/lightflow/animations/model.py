"""Bound the VM's output before it can affect a lamp."""

import logging
from dataclasses import dataclass
from math import isfinite

from ..output import Color

_LOGGER = logging.getLogger(__name__)


def _number(value, low, high):
    if (
        type(value) not in (int, float)
        or not low <= value <= high
        or not isfinite(value)
    ):
        raise ValueError(f"Expected a number in [{low}, {high}]")
    return value


def _color(data) -> Color:
    match data:
        case {"type": "hs", "hue": h, "saturation": s}:
            return _number(h, 0, 360), _number(s, 0, 100)
        case {"type": "kelvin", "kelvin": k}:
            return round(_number(k, 1000, 10000))
        case {"type": "xy", "x": x, "y": y}:
            point = {"x": _number(x, 0, 1), "y": _number(y, 0, 1)}
            if y > 0 and x + y <= 1:
                return point
    raise ValueError("Invalid color")


@dataclass(frozen=True)
class Cue:
    time: float
    member: int
    level: float | None
    color: Color | None
    duration: float


def decode(batch, count, previous, until, speed):
    """Timestamps are integer virtual microseconds. Convert to playback seconds."""
    commands, logs, done = batch
    if type(done) is not bool or len(commands) > 512 or len(logs) > 20:
        raise ValueError("Invalid animation batch")
    cues = []
    last = previous + 1
    for at, member, level, color, duration in commands:
        if type(at) is not int or not last <= at <= until:
            raise ValueError("Invalid animation time")
        if type(member) is not int or not -1 <= member < count:
            raise ValueError("Invalid animation member")
        if level is None and color is None:
            raise ValueError("Empty fade")
        cues.append(
            Cue(
                at / 1e6 / speed,
                member,
                None if level is None else _number(level, 0, 100) / 100,
                None if color is None else _color(color),
                _number(duration, 0, 86400) / speed,
            )
        )
        last = at
    for at, msg in logs:
        _LOGGER.debug("Animation at %s s: %r", at, msg)
    return cues, done
