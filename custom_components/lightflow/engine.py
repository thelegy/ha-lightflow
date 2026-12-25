"""Time-based lighting arbitration and native fade planning, independent of HA."""

from bisect import bisect_left
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import pairwise
from math import inf, isfinite
from typing import Any, cast

type HS = tuple[float, float]  # Degrees, percent


@dataclass(frozen=True)
class XY:
    x: float
    y: float


type Color = int | HS | XY

DEFAULT_WHITE = 5000

PRIORITY = {
    "base": 0,
    "scene": 20,
    "motion": 40,
    "manual": 60,
    "notification": 80,
    "blackout": 100,
}


def _interpolate(a: float | HS, b: float | HS, ratio: float) -> float | HS:
    if isinstance(a, tuple) and isinstance(b, tuple):
        # Interpolate hue on the shorter arc across the red seam.
        arc = (b[0] - a[0] + 180) % 360 - 180
        hue = (a[0] + arc * ratio) % 360
        return hue, a[1] + (b[1] - a[1]) * ratio
    if isinstance(a, tuple) or isinstance(b, tuple):
        raise TypeError("Mixed brightness and hue keyframes")
    return a + (b - a) * ratio


@dataclass(frozen=True)
class Track[T: (float, HS)]:
    """Linear keyframes in seconds relative to a monotonic start time."""

    start: float
    points: tuple[tuple[float, T], ...]
    loop: bool = True

    def __post_init__(self) -> None:
        if (
            len(self.points) < 2
            or self.points[0][0] != 0
            or any(
                not a < b or not isfinite(b) for (a, _), (b, _) in pairwise(self.points)
            )
            or (self.loop and self.points[0][1] != self.points[-1][1])
        ):
            raise ValueError(
                "Expected increasing times from zero and a closed loop if repeating"
            )

    @property
    def duration(self) -> float:
        return self.points[-1][0]

    def sample(self, now: float) -> tuple[T, float]:
        """Return the value and next absolute boundary, holding a finite track's end."""
        phase = now - self.start
        if self.loop:
            phase %= self.duration
            # A fractional offset can round back to the current clock tick.
            if now + (self.duration - phase) <= now:
                phase = 0.0
        for (t, a), (end, b) in pairwise(self.points):
            boundary = now + (end - phase)
            if boundary > now:
                ratio = max(0.0, phase - t) / (end - t)
                return cast(T, _interpolate(a, b, ratio)), boundary
        return self.points[-1][1], inf


@dataclass(frozen=True)
class ColorFade:
    """Approximate native white fades in mireds and chromatic fades in xy."""

    start: float
    duration: float
    initial: Color
    target: Color
    xy_path: tuple[XY, XY] | None = None

    def sample(self, now: float) -> tuple[Color, float]:
        end = self.start + self.duration
        if now >= end:
            return self.target, inf
        t = max(0.0, (now - self.start) / self.duration)
        if isinstance(self.initial, int) and isinstance(self.target, int):
            return round(1 / ((1 - t) / self.initial + t / self.target)), end
        assert self.xy_path is not None
        a, b = self.xy_path
        return XY(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t), end


@dataclass(frozen=True)
class Demand:
    key: str
    source: str
    level: float | Track[float] | None = None
    color: Color | Track[HS] | ColorFade | None = None
    until: float = inf


@dataclass(frozen=True)
class Frame:
    level: float
    color: Color
    wake: float
    owner: str | None
    color_owner: str | None
    animated: bool
    level_track: Track[float] | None


def _winners(
    now: float, demands: Iterable[Demand]
) -> tuple[Demand | None, Demand | None]:
    # Stable sort puts the most recently created request first on ties.
    active = [d for d in demands if now < d.until]
    active.reverse()
    active.sort(key=lambda d: PRIORITY[d.source], reverse=True)
    return (
        next((d for d in active if d.level is not None), None),
        next((d for d in active if d.color is not None), None),
    )


def _frame(
    now: float,
    owner: Demand | None,
    tint: Demand | None,
) -> Frame:
    level = owner.level if owner and owner.level is not None else 0.0
    color = tint.color if tint else None
    level_end = color_end = inf
    level_track = None
    if isinstance(level, Track):
        level_track = level
        level, level_end = level.sample(now)
    if isinstance(color, (Track, ColorFade)):
        color, color_end = color.sample(now)
        if level == 0 and level_end == inf:
            # A hidden hue animation must not turn an immediate off into a long fade.
            color_end = inf
    if color is None:
        color = DEFAULT_WHITE
    boundary = min(level_end, color_end)
    return Frame(
        level,
        color,
        # A hidden lease can expire without interrupting the visible fade.
        min(boundary, owner.until if owner else inf, tint.until if tint else inf),
        owner.key if owner else None,
        tint.key if tint else None,
        isfinite(boundary),
        level_track if isfinite(level_end) else None,
    )


def resolve(now: float, demands: Iterable[Demand]) -> Frame:
    """Resolve unmasked demands in creation order, before color adjustments."""
    return _frame(now, *_winners(now, demands))


class Layout:
    """Independent brightness ramps, with extra knots only on migrated lamps."""

    def __init__(
        self, members: Iterable[str], mappings: Mapping[str, Mapping[str, Any]]
    ) -> None:
        self.curves: dict[str, list[tuple[float, float]]] = {}
        self.thresholds: dict[str, float] = {}
        for member in members:
            settings = mappings.get(member, {})
            self.thresholds[member] = settings.get("threshold", 0) / 100
            self.curves[member] = [
                (settings.get("start", 0) / 100, 0),
                *((x / 100, y / 100) for x, y in settings.get("points", [])),
                (settings.get("end", 100) / 100, settings.get("maximum", 100) / 100),
            ]

    def boundaries(self, members: Iterable[str]) -> set[float]:
        """Only native fades need to split at changes of slope."""
        return {x for m in members for x, _ in self.curves[m] if 0 < x < 1}

    def brightness(self, member: str, level: float) -> int:
        """Map composite brightness to a hardware target, clamping at each end."""
        curve = self.curves[member]
        for (start, low), (end, high) in pairwise(curve):
            if level < end:
                ratio = max(0.0, (level - start) / (end - start))
                # Keep fractional ramp endpoints from perturbing half steps.
                return round(round(255 * (low + (high - low) * ratio), 10))
        return round(255 * curve[-1][1])

    def composite_level(self, levels: dict[str, float]) -> float:
        """Invert the summed dimmer curves, retaining exact crossover points."""

        def output(level: float) -> int:
            return sum(self.brightness(member, level) for member in levels)

        measured = sum(round(value * 255) for value in levels.values())
        knots = sorted({0.0, 1.0} | self.boundaries(levels))
        index = bisect_left(knots, measured, key=output)
        if not index:
            return 0.0
        if index == len(knots):
            return 1.0
        left, right = knots[index - 1], knots[index]
        low, high = output(left), output(right)
        return left + (right - left) * (measured - low) / (high - low)

    def project(self, member: str, level: float | Track[float]) -> float | Track[float]:
        """Split a linear composite fade at every change of member slope."""
        if not isinstance(level, Track):
            return self.brightness(member, level) / 255
        first, last = level.points[0][1], level.points[-1][1]
        points = [(0.0, self.brightness(member, first) / 255)]
        for knot in self.boundaries([member]):
            if min(first, last) < knot < max(first, last):
                offset = level.duration * ((knot - first) / (last - first))
                if 0 < offset < level.duration:
                    points.append((offset, self.brightness(member, knot) / 255))
        points.append((level.duration, self.brightness(member, last) / 255))
        return Track(level.start, tuple(sorted(points)), loop=False)

    def members(self, level: float) -> tuple[int, ...]:
        return tuple(self.brightness(member, level) for member in self.curves)

    def adopt(self, levels: dict[str, int]) -> float:
        """Invert the combined dimmer output so the first edit keeps calibration."""

        def output(step: int) -> int:
            return sum(self.brightness(m, step / 255) for m in levels)

        measured = sum(levels.values())
        step = min(255, bisect_left(range(256), measured, key=output))
        if step and measured - output(step - 1) < output(step) - measured:
            step -= 1
        return step / 255

    def binary(
        self, member: str, now: float, level: float | Track[float]
    ) -> tuple[int, float]:
        """Switch once at the crossing of a manual fade, even on a late wake."""
        threshold = self.thresholds[member]

        def on(value: float) -> bool:
            # HA converts dashboard percentages to whole brightness steps.
            return value > 0 and round(255 * value) >= round(255 * threshold)

        if isinstance(level, Track):
            start, end = level.points[0][1], level.points[-1][1]
            if on(start) != on(end):
                fraction = min(1.0, max(0.0, (threshold - start) / (end - start)))
                crossing = level.start + level.duration * fraction
                if now < crossing:
                    return (255 if on(start) else 0), crossing
            level = end
        return (255 if on(level) else 0), inf


@dataclass(frozen=True)
class Fade:
    end: float
    level: float
    color: Color


def plan(
    now: float,
    demands: Iterable[Demand],
    boundaries: Iterable[float] = (),
    limit: float = 60,
) -> Fade:
    """Plan one native segment. Steady levels wait for expiry or an outside event."""
    if not isfinite(limit) or limit <= 0:
        raise ValueError("Expected positive finite transition limit")
    winners = _winners(now, demands)
    frame = _frame(now, *winners)
    if not frame.animated:
        return Fade(frame.wake, frame.level, frame.color)

    # Keep the outgoing winners even at expiry, so a held alert stays bright.
    end = min(frame.wake, now + limit)
    target = _frame(end, *winners)
    delta = target.level - frame.level
    if delta:
        crossings = (
            now + (end - now) * (boundary - frame.level) / delta
            for boundary in boundaries
        )
        # Ignore numerical noise at the boundary just reached.
        end = min((t for t in crossings if now + 1e-8 < t < end), default=end)
        target = _frame(end, *winners)
    return Fade(end, target.level, target.color)
