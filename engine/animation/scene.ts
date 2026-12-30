import { brightness, ramp, type Mapping } from "../layout.ts"
import { clamp } from "../math.ts"
import { at, blend, split, type Points } from "./bernstein.ts"
import { intensity, kelvin, type Color } from "./color.ts"

/** One aligned, absolute-time interval in the trusted engine. */
export interface SceneCurve {
  readonly start: number
  readonly duration: number
  readonly points: Points<Color>
  readonly mapping?: Mapping
  readonly continuous?: boolean
}

export function levelOf(color: Color, mapping?: Mapping) {
  const level = intensity(color)
  return mapping ? brightness(ramp(mapping), level) / 255 : level
}

export function colorAt(c: SceneCurve, now: number) {
  return at(c.points, c.duration ? (now - c.start) / c.duration : 1)
}

/** A finished animation holds its own final value, even under another owner. */
export function portion(c: SceneCurve, start: number, end: number): Points<Color> {
  const stop = c.start + c.duration
  if (start >= stop) return [c.points.at(-1)!]
  let points = c.points
  if (start > c.start) points = split(points, (start - c.start) / c.duration)[1]
  if (end < stop) points = split(points, clamp((end - start) / (stop - start)))[0]
  return points
}

// The default two-second pulse overlays warm white on the still-running scene.
export function notify(base: SceneCurve, start: number, now: number): SceneCurve {
  const weights = [0, 1, 0.25, 1, 0.25, 0]
  const interval = 0.4
  let i = 0
  while (i < 4 && start + (i + 1) * interval <= now) i++
  const end = Math.min(
    start + (i + 1) * interval,
    base.start + base.duration > now ? base.start + base.duration : Infinity,
  )
  const weight = (t: number) =>
    weights[i]! + (weights[i + 1]! - weights[i]!) * clamp((t - start) / interval - i)
  const points = blend(portion(base, now, end), [kelvin(2700)], [weight(now), weight(end)])
  return { start: now, duration: end - now, points, mapping: base.mapping }
}
