import type { Color as LampColor } from "../color.ts"
import { brightness, ramp } from "../layout.ts"
import { clamp, mod, round } from "../math.ts"
import { memberColor, type Adjustments, type Command, type Member } from "../output.ts"
import { sample, type Demand } from "../timing.ts"
import { at, interpolate, type Points } from "./bernstein.ts"
import { chromaticity, hueSaturation, kelvin, normalize, peak, black, type Color } from "./color.ts"
import { colorAt, levelOf, portion, tintColor, type SceneCurve } from "./scene.ts"

export const COMMAND_GAP = 0.05
// Keep some bandwidth for interruptions. Short authored transitions can be
// faster, but approximation alone should not consume the whole dispatch budget.
const APPROXIMATIONS_PER_SECOND = 5
const neutral = kelvin(5000)

function shiftColor(c: Color, temperature: number): Color {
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
}

// Warm each control at its time and dimming level. Normalize the resulting
// color so that a change in white point does not also drive the dimmer.
export function redshift(
  points: Points<Color>,
  seconds: number,
  shift: Adjustments,
  level: (c: Color, offset: number) => number = (c) => levelOf(c),
): Points<Color> {
  if (!shift.adaptive) return points
  const p = points.length === 1 && seconds > 0 ? [points[0], points[0]] : points
  return p.map((c, i) => {
    const offset = (seconds * i) / Math.max(1, p.length - 1)
    const temperature = shift.whiteAt(level(c, offset), offset)
    return shiftColor(c, temperature)
  }) as [Color, ...Color[]]
}

// The line from 6500 K to 2000 K has slope ~0.4 in xy. Project onto
// that axis to invert kelvin() without a singularity for saturated hues.
function warmth(color: Color) {
  const { x, y } = chromaticity(color)
  return x + 0.4 * y
}

const whites = Array.from({ length: 91 }, (_, i) => warmth(kelvin(1000 + 100 * i)))

export function temperature(color: Color, range: readonly [number, number]) {
  const w = warmth(color)
  const i = whites.findIndex((v) => v <= w)
  if (i <= 0) return clamp(i === 0 ? 1000 : 10000, ...range)
  const a = whites[i - 1]!
  const b = whites[i]!
  return clamp(round(1000 + 100 * (i - 1 + (a - w) / (a - b))), ...range)
}

/** Sample a manual fade in its requested mode before adaptive correction. */
export function manualTint(fade: SceneCurve, now: number, mode: LampColor): LampColor {
  const point = colorAt(fade, now)
  if (typeof mode === "number") return temperature(point, [1000, 10000])
  return "x" in mode ? chromaticity(point) : hueSaturation(point)
}

export type Target = Pick<Command, "brightness" | "color">
export function target(
  color: Color,
  member: Member,
  level = levelOf(color),
  override?: Command["color"],
): Target {
  const value = brightness(ramp(member.mapping), level)
  if (!value) return { brightness: 0, color: null }
  let tint: Command["color"] = null
  if (override !== undefined) tint = memberColor(member, override)
  else if (member.xy) tint = chromaticity(color)
  else if (member.chromatic) tint = hueSaturation(color)
  else if (member.kelvin) tint = temperature(color, member.kelvin)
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
  override?: Demand,
  joining = false,
) {
  const stop = curve.start + curve.duration
  const level = override?.level
  const levelEnd = level === undefined ? Infinity : sample(level, now)[1]
  const fade = override?.colorFade
  const tintEnd = fade ? fade.start + fade.duration : Infinity
  const end = Math.min(now < stop ? stop : Infinity, levelEnd, now < tintEnd ? tintEnd : Infinity)
  const horizon = Math.min(limit, Number.isFinite(end) ? end - now : shift.circadian ? 300 : 0)
  const levelAt = (c: Color, dt: number) =>
    level === undefined ? levelOf(c, curve.mapping) : sample(level, now + dt)[0]
  const points = portion(curve, now, now + horizon)
  const adjust = override?.color === undefined && shift.adaptive
  const p = adjust && !curve.composite ? redshift(points, horizon, shift, levelAt) : points
  function device(t: number): Target {
    const dt = t * horizon
    const c = curve.composite ? colorAt(curve, now + dt) : at(p, t)
    const value = levelAt(c, dt)
    let tint = override?.color
    if (fade && tint !== undefined && now + dt < tintEnd) {
      // Kelvin cannot represent the colored part of a transition. When
      // changing modes, adjust each endpoint in its own mode before mixing.
      const from = fade.manualFrom
      if (
        (member.xy || member.chromatic) &&
        (typeof from === "number") !== (typeof tint === "number")
      ) {
        const adjusted = (color: LampColor) => {
          const output = shift.adaptive ? shift.colorAt(color, value, dt) : color
          return tintColor(memberColor(member, output) ?? output)
        }
        let start = fade.points[0]
        if (from !== undefined) start = adjusted(from)
        else if (shift.adaptive) start = shiftColor(start, shift.whiteAt(value, dt))
        const point = interpolate(start, adjusted(tint), (now + dt - fade.start) / fade.duration)
        return target(point, member, value)
      }
      tint = manualTint(fade, now + dt, tint)
    }
    return target(
      adjust && curve.composite ? shiftColor(c, shift.whiteAt(value, dt)) : c,
      member,
      value,
      tint !== undefined && shift.adaptive ? shift.colorAt(tint, value, dt) : tint,
    )
  }
  const from = device(0)
  // The lamp fades from its actual state to the scene at the join deadline.
  // Only approximate the intervening curve once the lamp is following it.
  if (joining)
    return { from, to: device(1), seconds: horizon, wake: horizon ? now + horizon : Infinity }
  let budget = Math.max(1, Math.floor(horizon * APPROXIMATIONS_PER_SECOND + 1e-8))
  // A short flash whose endpoints match would disappear as one command.
  // Reserve two legs when the device gap allows a visible turning point.
  if (budget === 1 && horizon >= 2 * COMMAND_GAP && (p.length > 2 || curve.composite)) {
    const end = device(1)
    if (error(from, end, end, 0) < 0.025 && error(device(0.5), from, end, 0.5) > 0.025) budget = 2
  }
  let count = Math.min(budget, pieces(p))
  // Check the additional nonlinear device conversion on this candidate only.
  // The host commits one command and can replan after any intervening event.
  for (;;) {
    const to = device(1 / count)
    if (
      count === budget ||
      [0.5, 0.25, 0.75].every((t) => error(device(t / count), from, to, t) <= 0.025)
    ) {
      const seconds = horizon / count
      return { from, to, seconds, wake: seconds ? now + seconds : Infinity }
    }
    count = Math.min(budget, count * 2)
  }
}
