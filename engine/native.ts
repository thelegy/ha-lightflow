import { interpolate } from "./animation/bernstein.ts"
import { chromaticity, hueSaturation } from "./animation/color.ts"
import { tintColor } from "./animation/scene.ts"
import type { Color } from "./color.ts"
import { mod } from "./math.ts"
import type { Command, Member } from "./output.ts"

export type Target = Pick<Command, "brightness" | "color">
export interface Transition extends Target {
  readonly from: Target
  readonly at: number
  readonly end: number
}

const arc = (a: number, b: number) => mod(b - a + 180, 360) - 180

// Keep white-to-white fades in reciprocal temperature. For a change of
// mode, project both endpoints onto the lamp's chromatic controls.
function coordinates(member: Member, a: Color, b: Color) {
  if (typeof a === "number" && typeof b === "number") return ["white", a, b] as const
  if (typeof a === "object" && !("x" in a) && typeof b === "object" && !("x" in b))
    return ["hs", a, b] as const
  if (member.xy) {
    const xy = (c: Color) => (typeof c === "object" && "x" in c ? c : chromaticity(tintColor(c)))
    return ["xy", xy(a), xy(b)] as const
  }
  const hs = (c: Color) => (typeof c === "object" && !("x" in c) ? c : hueSaturation(tintColor(c)))
  return ["hs", hs(a), hs(b)] as const
}

export function nativeColor(
  member: Member,
  a: Color | null,
  b: Color | null,
  t: number,
): Color | null {
  if (!a || t >= 1) return b
  if (!b || t <= 0) return a
  const [mode, x, y] = coordinates(member, a, b)
  if (mode === "white") return 1 / interpolate(1 / x, 1 / y, t)
  if (mode === "xy") return { x: interpolate(x.x, y.x, t), y: interpolate(x.y, y.y, t) }
  return [mod(x[0] + t * arc(x[0], y[0]), 360), interpolate(x[1], y[1], t)]
}

export function nativeAt(member: Member, from: Target, to: Target, t: number): Target {
  return {
    brightness: interpolate(from.brightness, to.brightness, t),
    color: nativeColor(member, from.color, to.color, t),
  }
}

/** Estimate the device, including a partially completed or interrupted fade. */
export function currentTarget(member: Member, last: Transition | undefined, now: number): Target {
  if (!last)
    return {
      brightness: member.on ? (member.brightness ?? 255) : 0,
      color: member.on ? (member.color ?? null) : null,
    }
  const { from, at, end, brightness, color } = last
  const to = { brightness, color: color ?? (brightness ? from.color : null) }
  return now >= end ? to : nativeAt(member, from, to, Math.max(0, (now - at) / (end - at)))
}

export function targetError(member: Member, actual: Target, predicted: Target) {
  const level = Math.abs(actual.brightness - predicted.brightness) / 255
  if (!actual.color || !predicted.color) return level
  const [mode, x, y] = coordinates(member, actual.color, predicted.color)
  const tint =
    mode === "white"
      ? Math.abs(1 / x - 1 / y) * 1000
      : mode === "xy"
        ? Math.hypot(x.x - y.x, x.y - y.y)
        : Math.max((Math.abs(arc(x[0], y[0])) * x[1]) / 36000, Math.abs(x[1] - y[1]) / 100)
  return Math.max(level, tint * Math.cbrt(actual.brightness / 255))
}
