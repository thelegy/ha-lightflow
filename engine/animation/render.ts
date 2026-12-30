import { brightness, ramp } from "../layout.ts"
import { clamp, mod, round } from "../math.ts"
import type { Adjustments, Command, Member } from "../output.ts"
import { at, interpolate, type Points } from "./bernstein.ts"
import { chromaticity, hueSaturation, kelvin, normalize, peak, black, type Color } from "./color.ts"
import { levelOf, portion, type SceneCurve } from "./scene.ts"

export const COMMAND_GAP = 0.05
// Keep some bandwidth for interruptions. Short authored transitions can be
// faster, but approximation alone should not consume the whole dispatch budget.
const APPROXIMATIONS_PER_SECOND = 5
const neutral = kelvin(5000)

// Warm each control at its time and dimming level. Normalize the resulting
// color so that a change in white point does not also drive the dimmer.
export function redshift(
  points: Points<Color>,
  seconds: number,
  shift: Adjustments,
): Points<Color> {
  if (!shift.adaptive) return points
  const p = points.length === 1 && shift.circadian ? [points[0], points[0]] : points
  return p.map((c, i) => {
    const temperature = shift.whiteAt(levelOf(c), (seconds * i) / Math.max(1, p.length - 1))
    if (temperature === 5000) return c
    const warm = kelvin(temperature)
    const { color, scale } = normalize(c)
    const shifted = {
      L: color.L,
      a: color.a + color.L * (warm.a / warm.L - neutral.a / neutral.L),
      b: color.b + color.L * (warm.b / warm.L - neutral.b / neutral.L),
    }
    const before = peak(color),
      after = peak(shifted)
    if (before <= 0 || after <= 0) return c
    const result = interpolate(black, shifted, Math.cbrt(before / after) * scale)
    // Keep the original control if the shifted one cannot be represented.
    return [result.L, result.a, result.b].every(Number.isFinite) ? result : c
  }) as [Color, ...Color[]]
}

function temperature(color: Color, range: readonly [number, number]) {
  // Project to a white-only lamp's range with McCamy's CCT approximation.
  const { x, y } = chromaticity(color)
  const n = (x - 0.332) / (0.1858 - y)
  const k = 449 * n ** 3 + 3525 * n ** 2 + 6823.3 * n + 5520.33
  return round(clamp(Number.isFinite(k) ? k : 5000, ...range))
}

export type Target = Pick<Command, "brightness" | "color">
export function target(color: Color, member: Member, mapping?: SceneCurve["mapping"]): Target {
  const value = brightness(ramp(member.mapping), levelOf(color, mapping))
  const tint = !value
    ? null
    : member.xy
      ? chromaticity(color)
      : member.chromatic
        ? hueSaturation(color)
        : member.kelvin
          ? temperature(color, member.kelvin)
          : null
  return { brightness: value, color: tint }
}

function error(actual: Target, a: Target, b: Target, t: number) {
  const level = Math.abs(actual.brightness - interpolate(a.brightness, b.brightness, t)) / 255
  const c = actual.color,
    x = a.color ?? b.color,
    y = b.color ?? a.color
  let tint = 0
  if (c && x && y) {
    if (typeof c === "number" && typeof x === "number" && typeof y === "number") {
      tint = Math.abs(1 / c - interpolate(1 / x, 1 / y, t)) * 1000
    } else if (Array.isArray(c) && Array.isArray(x) && Array.isArray(y)) {
      const arc = mod(y[0] - x[0] + 180, 360) - 180
      const hue = Math.abs(mod(c[0] - x[0] - t * arc + 180, 360) - 180)
      tint = Math.max((hue * c[1]) / 36000, Math.abs(c[1] - interpolate(x[1], y[1], t)) / 100)
    } else if (
      typeof c === "object" &&
      "x" in c &&
      typeof x === "object" &&
      "x" in x &&
      typeof y === "object" &&
      "x" in y
    ) {
      tint = Math.hypot(c.x - interpolate(x.x, y.x, t), c.y - interpolate(x.y, y.y, t))
    }
  }
  return Math.max(level, tint * Math.cbrt(actual.brightness / 255))
}

// The second derivative is a Bernstein curve of the scaled second
// differences. Its largest control norm bounds linear-interpolation error
// on an interval of width h by M*h²/8. A single straight fade has M = 0.
function pieces(p: Points<Color>) {
  let second = 0
  const n = p.length - 1
  for (let i = 1; i < n; i++) {
    const a = p[i - 1]!,
      b = p[i]!,
      c = p[i + 1]!
    second = Math.max(
      second,
      Math.hypot(a.L - 2 * b.L + c.L, a.a - 2 * b.a + c.a, a.b - 2 * b.b + c.b),
    )
  }
  return Math.max(1, Math.ceil(Math.sqrt((n * (n - 1) * second) / (8 * 0.025))))
}

/** Return only the next command. Later edits can invalidate the rest. */
export function planCurve(
  curve: SceneCurve,
  now: number,
  limit: number,
  shift: Adjustments,
  member: Member,
) {
  const stop = curve.start + curve.duration
  const moving = now < stop
  const horizon = moving ? Math.min(limit, stop - now) : shift.circadian ? Math.min(limit, 300) : 0
  const p = redshift(portion(curve, now, now + horizon), horizon, shift)
  const device = (c: Color) => target(c, member, curve.mapping)
  const from = device(p[0])
  let budget = Math.max(1, Math.floor(horizon * APPROXIMATIONS_PER_SECOND + 1e-8))
  // A short flash whose endpoints match would disappear as one command.
  // Reserve two legs when the device gap allows a visible turning point.
  if (budget === 1 && horizon >= 2 * COMMAND_GAP && p.length > 2) {
    const end = device(p.at(-1)!)
    if (error(from, end, end, 0) < 0.025 && error(device(at(p, 0.5)), from, end, 0.5) > 0.025)
      budget = 2
  }
  let count = Math.min(budget, pieces(p))
  // Check the additional nonlinear device conversion on this candidate only.
  // The host commits one command and can replan after any intervening event.
  for (;;) {
    const to = device(at(p, 1 / count))
    if (
      count === budget ||
      [0.5, 0.25, 0.75].every((t) => error(device(at(p, t / count)), from, to, t) <= 0.025)
    ) {
      const seconds = horizon / count
      return { from, to, seconds, wake: seconds ? now + seconds : Infinity }
    }
    count = Math.min(budget, count * 2)
  }
}
