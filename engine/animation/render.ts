import { DEFAULT_WHITE } from "../color.ts"
import { brightness, inputLevel, ramp } from "../layout.ts"
import { clamp, round } from "../math.ts"
import {
  currentTarget,
  nativeAt,
  nativeColor,
  targetError,
  type Target,
  type Transition,
} from "../native.ts"
import { memberColor, type Adjustments, type Command, type Member } from "../output.ts"
import { NOTIFICATION_WHITE, sample, type Demand, type Pulse } from "../timing.ts"
import { at, interpolate, type Points } from "./bernstein.ts"
import { chromaticity, hueSaturation, kelvin, normalize, peak, black, type Color } from "./color.ts"
import { compose, levelOf, portion, tintColor, type SceneCurve } from "./scene.ts"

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
  current: Target,
  override?: Demand,
  joining = false,
) {
  const stop = curve.start + curve.duration
  const level = override?.level
  const levelEnd = level === undefined ? Infinity : sample(level, now)[1]
  const tintEnd = override?.colorEnd ?? Infinity
  const end = Math.min(now < stop ? stop : Infinity, levelEnd, now < tintEnd ? tintEnd : Infinity)
  const horizon = Math.min(limit, Number.isFinite(end) ? end - now : shift.circadian ? 300 : 0)
  const levelAt = (c: Color, dt: number) =>
    level === undefined ? levelOf(c) : sample(level, now + dt)[0]
  const clipped = portion(curve, now, now + horizon)
  const adjust = override?.color === undefined && shift.adaptive
  const p = compose(
    clipped,
    adjust ? (points) => redshift(points, horizon, shift, levelAt) : undefined,
    curve.entry?.origins?.[member.id],
  )
  function device(t: number): Target {
    const dt = t * horizon
    const c = at(p, t)
    const value = level === undefined ? levelOf(c, curve.mapping) : levelAt(c, dt)
    const tint = override?.color
    if (tint === undefined) return target(c, member, value)
    const adjusted = shift.adaptive ? shift.colorAt(tint, levelAt(c, dt), dt) : tint
    let color = memberColor(member, adjusted)
    if (color && Number.isFinite(tintEnd) && now + dt < tintEnd) {
      // Divide the same native transition at brightness deadlines. The
      // source has already been adjusted and limited for this member.
      color = nativeColor(member, current.color, color, dt / (tintEnd - now))
      if (typeof color === "number") color = round(color)
    }
    return target(c, member, value, color)
  }
  // The lamp fades from its actual state to the scene at the join deadline.
  // Only approximate the intervening curve once the lamp is following it.
  if (joining)
    return {
      from: device(0),
      to: device(1),
      seconds: horizon,
      wake: horizon ? now + horizon : Infinity,
    }
  return approximate(member, current, now, horizon, device, p)
}

// Both authored curves and notifications use the same native fade budget.
function approximate(
  member: Member,
  current: Target,
  now: number,
  horizon: number,
  device: (t: number) => Target,
  points?: Points<Color>,
) {
  const from = device(0)
  let budget = Math.max(1, Math.floor(horizon * APPROXIMATIONS_PER_SECOND + 1e-8))
  // A short flash whose endpoints match would disappear as one command.
  // Reserve two legs when the device gap allows a visible turning point.
  if (budget === 1 && horizon >= 2 * COMMAND_GAP && (!points || points.length > 2)) {
    const end = device(1)
    if (
      targetError(member, from, end) < 0.025 &&
      targetError(member, device(0.5), nativeAt(member, current, end, 0.5)) > 0.025
    )
      budget = 2
  }
  let count = Math.min(budget, points ? pieces(points) : 1)
  // Check the additional nonlinear device conversion on this candidate only.
  // The host commits one command and can replan after any intervening event.
  for (;;) {
    const to = device(1 / count)
    if (
      count === budget ||
      [0.5, 0.25, 0.75].every(
        (t) => targetError(member, device(t / count), nativeAt(member, current, to, t)) <= 0.025,
      )
    ) {
      const seconds = horizon / count
      return { from, to, seconds, wake: seconds ? now + seconds : Infinity }
    }
    count = Math.min(budget, count * 2)
  }
}

// Sample the ordinary device transition, including its native interpolation,
// calibration and adaptive tint. Only the incoming white still needs adjusting.
export function planMix(
  pulse: Pulse | undefined,
  base: Transition,
  now: number,
  limit: number,
  shift: Adjustments,
  member: Member,
  current: Target,
) {
  const end = pulse ? sample(pulse.weight, now)[1] : Infinity
  const horizon = Math.min(limit, end - now, base.end > now ? base.end - now : Infinity)
  function device(t: number): Target {
    const dt = t * horizon
    const at = now + dt
    const { brightness, color } = currentTarget(member, base, at)
    const weight = pulse && sample(pulse.weight, at)[0]
    // Keep exact native coordinates at the join, including kelvin and xy.
    if (!weight)
      return {
        brightness: round(brightness),
        color: typeof color === "number" ? round(color) : color,
      }
    const level = inputLevel(inputLevel(brightness / 255, member.mapping), pulse.mapping)
    const from = tintColor(color ?? DEFAULT_WHITE, level)
    const white = shift.adaptive
      ? shiftColor(NOTIFICATION_WHITE, shift.whiteAt(1, dt))
      : NOTIFICATION_WHITE
    const mixed = interpolate(from, white, weight)
    return target(mixed, member, levelOf(mixed, pulse.mapping))
  }
  if (pulse) return approximate(member, current, now, horizon, device)
  // Normally the last leg is already on the regular transition. After early
  // cancellation, rejoin a long fade before continuing to its deadline.
  if (base.at < now && base.end > now + horizon && targetError(member, current, device(0)) > 0.025)
    return { to: device(1), seconds: horizon, wake: now + (horizon || COMMAND_GAP) }
}
