"""Time-based lighting arbitration and native fade planning, independent of HA."""

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import accumulate, pairwise
from math import inf, isfinite, sumprod
from typing import cast

type HS = tuple[float, float]  # Degrees, percent
type Color = int | HS  # Kelvin or hue and saturation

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
class Demand:
    key: str
    source: str
    level: float | Track[float] | None = None
    color: Color | Track[HS] | None = None
    until: float = inf


@dataclass(frozen=True)
class Frame:
    level: float
    color: Color
    wake: float
    owner: str | None
    color_owner: str | None
    animated: bool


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
    daylight: float,
    owner: Demand | None,
    tint: Demand | None,
) -> Frame:
    level = owner.level if owner and owner.level is not None else 0.0
    color = tint.color if tint else None
    level_end = color_end = inf
    if isinstance(level, Track):
        level, level_end = level.sample(now)
    if isinstance(color, Track):
        color, color_end = color.sample(now)
        if level == 0 and level_end == inf:
            # A hidden hue animation must not turn an immediate off into a long fade.
            color_end = inf
    if color is None:
        color = round(2000 + level * (700 + 2300 * daylight))
    boundary = min(level_end, color_end)
    return Frame(
        level,
        color,
        # A hidden lease can expire without interrupting the visible fade.
        min(boundary, owner.until if owner else inf, tint.until if tint else inf),
        owner.key if owner else None,
        tint.key if tint else None,
        isfinite(boundary),
    )


def resolve(now: float, demands: Iterable[Demand], daylight: float) -> Frame:
    """Resolve unmasked demands in creation order, with normalized daylight."""
    return _frame(now, daylight, *_winners(now, demands))


class Layout:
    """Ordered bulb ramps calibrated so total rated output follows lamp level."""

    def __init__(self, weights: tuple[float, ...], overlap: float = 0.0) -> None:
        if not weights or any(w <= 0 or not isfinite(w) for w in weights):
            raise ValueError("Expected positive bulb weights")
        if not 0 <= overlap <= 1:
            raise ValueError("Expected overlap between zero and one")
        self.weights = weights
        edges = tuple(accumulate(weights, initial=0.0))
        # Widen each sequential ramp toward the full lamp range as overlap rises.
        self._ramps = tuple(
            (a * (1 - overlap), b * (1 - overlap) + edges[-1] * overlap)
            for a, b in pairwise(edges)
        )
        # Between starts and ends total output is linear. Invert that relationship
        # once so callers can ask for brightness in units of actual rated output.
        steps = sorted({x for ramp in self._ramps for x in ramp})
        self._knots = tuple((sumprod(weights, self._levels(x)), x) for x in steps)
        total = self._knots[-1][0]
        self.boundaries = tuple(output / total for output, _ in self._knots[1:-1])

    def _levels(self, step: float) -> tuple[float, ...]:
        return tuple(min(1.0, max(0.0, (step - a) / (b - a))) for a, b in self._ramps)

    def members(self, level: float) -> tuple[int, ...]:
        """Return each member's target from off to 255."""
        output = level * self._knots[-1][0]
        for (low, a), (high, b) in pairwise(self._knots):
            if low <= output <= high:
                step = a + (output - low) * (b - a) / (high - low)
                return tuple(round(255 * v) for v in self._levels(step))
        raise ValueError("Expected brightness between zero and one")


@dataclass(frozen=True)
class Fade:
    end: float
    brightness: tuple[int, ...]
    color: Color


def plan(
    now: float,
    demands: Iterable[Demand],
    daylight: float,
    layout: Layout,
    limit: float = 60,
) -> Fade:
    """Plan one native segment. Steady levels wait for expiry or an outside event."""
    if not isfinite(limit) or limit <= 0:
        raise ValueError("Expected positive finite transition limit")
    winners = _winners(now, demands)
    frame = _frame(now, daylight, *winners)
    if not frame.animated:
        return Fade(frame.wake, layout.members(frame.level), frame.color)

    # Keep the outgoing winners even at expiry, so a held alert stays bright.
    end = min(frame.wake, now + limit)
    target = _frame(end, daylight, *winners)
    delta = target.level - frame.level
    if delta:
        crossings = (
            now + (end - now) * (boundary - frame.level) / delta
            for boundary in layout.boundaries
        )
        # Ignore numerical noise at the boundary just reached.
        end = min((t for t in crossings if now + 1e-8 < t < end), default=end)
        target = _frame(end, daylight, *winners)
    return Fade(end, layout.members(target.level), target.color)
