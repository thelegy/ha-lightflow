"""Bound the VM's output before it can affect a lamp."""

import logging
from dataclasses import dataclass
from math import isfinite

from ..engine import XY, Color
from .expression import Expression, blend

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
            point = XY(_number(x, 0, 1), _number(y, 0, 1))
            if y > 0 and x + y <= 1:
                return point
    raise ValueError("Invalid color")


def _crossings(bound, lines):
    """Find each change of the lowest or highest line on the unit interval."""
    # Winners of a minimum have decreasing slopes (increasing for a maximum).
    # Discard lines overtaken before they could win, including parallel ties.
    envelope = []
    for slope, start in sorted(lines, reverse=bound is min):
        while envelope:
            previous, value, since = envelope[-1]
            if slope != previous:
                at = (value - start) / (slope - previous)
                if at > since:
                    break
            envelope.pop()
        else:
            at = 0
        envelope.append((slope, start, at))
    for _, _, at in envelope:
        if 0 < at < 1:
            yield at


def _expression(data, tint, at, duration):
    """Compile only known operators. Ramp timestamps stay in virtual microseconds."""
    seed = None
    remaining = 128
    saved = {}
    bounds = []

    def parse(node, is_color, depth=0):
        nonlocal seed, remaining
        remaining -= 1
        if depth > 16 or remaining < 0:
            raise ValueError("Animation expression too complex")

        def child(value, chromatic=is_color):
            return parse(value, chromatic, depth + 1)

        match node:
            case ["start", int(key)] if is_color == tint:
                if seed is not None and seed != key:
                    raise ValueError("Inconsistent animation source")
                seed = key
                return lambda source, t: source[0]
            case ["saved", int(slot), value] if is_color == tint:
                definition = child(value)
                if slot in saved:
                    raise ValueError("Duplicate saved value")
                saved[slot] = definition
                return lambda source, t: source[1][slot]
            case ["saved", int(slot)] if is_color == tint:
                saved.setdefault(slot, None)
                return lambda source, t: source[1][slot]
            case ["fade", int(start), int(end), a, b] if (
                0 <= start <= at < end <= start + 86_400_000_000
            ):
                left, right = child(a), child(b)
                return lambda source, t: blend(
                    left(source, t),
                    right(source, t),
                    (t - start) / (end - start),
                    is_color,
                )
            case ["mix", a, b, w]:
                left, right, weight = child(a), child(b), child(w, False)
                return lambda source, t: blend(
                    left(source, t), right(source, t), weight(source, t), is_color
                )
            case ["min" | "max" as op, first, *rest] if not is_color:
                args = [child(n) for n in [first, *rest]]
                bound = min if op == "min" else max
                bounds.append((bound, args))
                return lambda source, t: bound(arg(source, t) for arg in args)
            case _:
                value = _color(node) if is_color else _number(node, -1e12, 1e12)
                return lambda source, t: value

    sample = parse(data, tint)
    span = round(duration * 1e6)

    def bind(initial, previous):
        # Resolve settled inputs once at dispatch, in dependency order. Only
        # values referenced by this interval survive to the next one.
        values = {}
        start = initial if tint else initial * 100
        source = (start, values)
        for slot, definition in saved.items():
            values[slot] = (
                previous.get(slot, start)
                if definition is None
                else definition(source, at)
            )

        def evaluate(fraction):
            result = sample(source, at + span * fraction)
            return result if tint else min(100, max(0, result)) / 100

        def crossings(lo, hi):
            # Use straight lines between endpoints as candidates for curves.
            left, right = at + span * lo, at + span * hi
            for bound, args in bounds:
                lines = []
                for arg in args:
                    start = arg(source, left)
                    lines.append((arg(source, right) - start, start))
                yield from _crossings(bound, lines)

        return evaluate, values, crossings

    return Expression(seed, bind)


@dataclass(frozen=True)
class Cue:
    time: float
    member: int
    level: float | Expression | None
    color: Color | Expression | None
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
        duration = _number(duration, 0, 86400)
        if isinstance(level, list):
            level = _expression(level, False, at, duration)
        elif level is not None:
            level = _number(level, 0, 100) / 100
        if isinstance(color, list):
            color = _expression(color, True, at, duration)
        elif color is not None:
            color = _color(color)
        if (
            level is not None
            and color is not None
            and isinstance(level, Expression) != isinstance(color, Expression)
        ):
            raise ValueError("Inconsistent animation channels")
        cues.append(Cue(at / 1e6 / speed, member, level, color, duration / speed))
        last = at
    for at, msg in logs:
        _LOGGER.debug("Animation at %s s: %r", at, msg)
    return cues, done
