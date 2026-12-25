"""Resolve a bounded symbolic segment against one lamp at playback time."""

from collections.abc import Callable
from dataclasses import dataclass
from math import isclose

from ..engine import Color, ColorFade
from ..output import as_xy


def blend(a, b, weight, tint):
    if weight <= 0 or a == b:
        return a
    if weight >= 1:
        return b
    if not tint:
        return a * (1 - weight) + b * weight
    path = None if isinstance(a, int) and isinstance(b, int) else (as_xy(a), as_xy(b))
    return ColorFade(0, 1, a, b, path).sample(weight)[0]


@dataclass(frozen=True)
class Expression:
    seed: int | None
    bind: Callable


def same_color(a: Color, b: Color) -> bool:
    """Ignore roundoff between the virtual clock and the lamp's monotonic clock."""
    if a == b:
        return True
    if isinstance(a, int) and isinstance(b, int):
        return False
    x, y = as_xy(a), as_xy(b)
    return isclose(x.x, y.x, abs_tol=1e-6) and isclose(x.y, y.y, abs_tol=1e-6)


def _close(a, b, tint):
    if not tint:
        return abs(a - b) <= 0.01
    if isinstance(a, int) and isinstance(b, int):
        return abs(1e6 / a - 1e6 / b) <= 3
    x, y = as_xy(a), as_xy(b)
    return max(abs(x.x - y.x), abs(x.y - y.y)) <= 0.01


def transitions(sample: Callable, duration: float, tint: bool, crossings: Callable):
    """Approximate curved paths with up to eight native transitions per segment."""

    def split(lo, a, hi, b, depth):
        seconds = (hi - lo) * duration
        if depth < 3 and seconds >= 0.2:
            # A narrow peak can fall entirely between the regular probes.
            for t in crossings(lo, hi):
                if min(t, 1 - t) * seconds < 0.1:
                    continue
                point = lo + (hi - lo) * t
                value = sample(point)
                if not _close(value, blend(a, b, t, tint), tint):
                    yield from split(lo, a, point, value, depth + 1)
                    yield from split(point, value, hi, b, depth + 1)
                    return
            mid = (lo + hi) / 2
            actual = sample(mid)
            # A symmetric clamp can agree at the midpoint and miss both shoulders.
            if not _close(actual, blend(a, b, 0.5, tint), tint) or any(
                not _close(sample(lo + (hi - lo) * t), blend(a, b, t, tint), tint)
                for t in (0.25, 0.75)
            ):
                yield from split(lo, a, mid, actual, depth + 1)
                yield from split(mid, actual, hi, b, depth + 1)
                return
        yield lo * duration, b, (hi - lo) * duration

    yield from split(0, sample(0), 1, sample(1), 0)
