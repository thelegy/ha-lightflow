"""Executable design sketch. All times are seconds on one monotonic clock."""

from dataclasses import dataclass, replace
from math import isfinite


@dataclass(frozen=True)
class Loop:
    """Linear brightness track with a continuous wrap."""

    start: float
    points: tuple[tuple[float, float], ...]

    def __post_init__(self):
        if (len(self.points) < 2 or self.points[0][0] != 0
                or self.points[0][1] != self.points[-1][1]
                or any(not isfinite(t) or not 0 <= b <= 1 for t, b in self.points)
                or any(a[0] >= b[0] for a, b in zip(self.points, self.points[1:]))):
            raise ValueError("Expected increasing times from zero and a closed loop")

    def sample(self, now):
        phase = (now - self.start) % self.points[-1][0]
        for (t, a), (end, b) in zip(self.points, self.points[1:]):
            if phase < end:
                return a + (b - a) * (phase - t) / (end - t), now + (end - phase)
        raise ValueError("Invalid clock")


@dataclass(frozen=True)
class Demand:
    key: str
    priority: int
    level: float | Loop | None = None
    kelvin: int | None = None
    until: float = float("inf")


@dataclass(frozen=True)
class Frame:
    level: float
    kelvin: int
    wake: float
    owner: str | None


def resolve(now, demands, daylight, blocked=frozenset()):
    """Input is the current registry in creation order, newest wins ties."""
    active = [d for d in demands if now < d.until and d.key not in blocked]
    active.reverse()
    active.sort(key=lambda d: d.priority, reverse=True)
    wake = min((d.until for d in active), default=float("inf"))
    source = next((d for d in active if d.level is not None), None)
    level = source.level if source else 0
    if isinstance(level, Loop):
        level, boundary = level.sample(now)
        wake = min(wake, boundary)
    if not 0 <= level <= 1 or not 0 <= daylight <= 1:
        raise ValueError("Expected normalized brightness and daylight")
    white = next((d.kelvin for d in active if d.kelvin is not None), None)
    if white is None:
        white = round(2000 + level * (700 + 2300 * daylight))
    return Frame(level, white, wake, source.key if source else None)


def members(level, count):
    """Equal-output bulbs. Zero means off. Other values are HA brightness."""
    if count < 1 or not 0 <= level <= 1:
        raise ValueError("Invalid lamp")
    return tuple(round(255 * min(1, max(0, count * level - i))) for i in range(count))


@dataclass(frozen=True)
class Fade:
    end: float
    brightness: tuple[int, ...]
    kelvin: int


def plan(now, demands, daylight, count, blocked=frozenset(), limit=60):
    """Plan one linear segment after joining the current frame. Hold daylight fixed."""
    if not isfinite(limit) or limit <= 0:
        raise ValueError("Expected positive finite transition limit")
    frame = resolve(now, demands, daylight, blocked)
    end = min(frame.wake, now + limit)
    # Sample the outgoing owner at the endpoint, even if its lease ends there.
    outgoing = [replace(d, until=float("inf")) for d in demands if now < d.until]
    target = resolve(end, outgoing, daylight, blocked)
    delta = target.level - frame.level
    if delta:
        crossings = (now + (end - now) * (i / count - frame.level) / delta
                     for i in range(1, count))
        # Ignore numerical noise at the boundary just reached.
        end = min((t for t in crossings if now + 1e-8 < t < end), default=end)
        target = resolve(end, outgoing, daylight, blocked)
    return Fade(end, members(target.level, count), target.kelvin)


if __name__ == "__main__":
    scene = Demand("dusk", 20, Loop(0, ((0, .2), (30, .8), (60, .2))))
    motion = Demand("motion", 40, .9, until=25)
    bell = Demand("bell", 80, 1, 4500, until=27)
    for t in (12, 18, 24, 25, 27, 30, 45, 60):
        live = [scene] + ([motion] if t >= 18 else []) + ([bell] if t >= 24 else [])
        frame = resolve(t, live, .5)
        print(f"{t:2}s {frame.owner:7} {frame.level:4.0%} {frame.kelvin} K "
              f"{members(frame.level, 3)}")
