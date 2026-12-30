"""Bound the VM's output before it can affect a lamp."""

from dataclasses import dataclass
from math import inf
from sys import float_info


def _number(value, low=-inf, high=inf):
    if (
        type(value) not in (int, float)
        or not -float_info.max <= value <= float_info.max
    ):
        raise ValueError("Expected a finite number")
    if not low <= value <= high:
        raise ValueError(f"Expected a number in [{low}, {high}]")
    return value


def _curve(points):
    """Control points can extend beyond the range of the displayed colors."""
    if not isinstance(points, list) or not 1 <= len(points) <= 17:
        raise ValueError("Invalid curve degree")
    result = []
    for p in points:
        if not isinstance(p, dict) or set(p) != {"L", "a", "b"}:
            raise ValueError("Invalid Oklab color")
        result.append({k: _number(v) for k, v in p.items()})
    return result


@dataclass(frozen=True)
class Cue:
    time: float
    member: int
    points: list[dict[str, float]]
    duration: float


def decode(batch, count, previous, until, speed):
    """Timestamps are integer virtual microseconds. Convert to playback seconds."""
    commands, done = batch
    if type(done) is not bool or not isinstance(commands, list) or len(commands) > 512:
        raise ValueError("Invalid animation batch")
    cues = []
    last = previous + 1
    for at, members, points, duration in commands:
        if type(at) is not int or not last <= at <= until:
            raise ValueError("Invalid animation time")
        if (
            not isinstance(members, list)
            or not members
            or len(cues) + len(members) > 512
        ):
            raise ValueError("Invalid animation selection")
        controls = _curve(points)
        if duration == 0 and len(controls) != 1:
            raise ValueError("Invalid jump")
        seconds = _number(duration, 0, 86400) / speed
        for member in members:
            if type(member) is not int or not 0 <= member < count:
                raise ValueError("Invalid animation member")
            cues.append(Cue(at / 1e6 / speed, member, controls, seconds))
        last = at
    return cues, done
