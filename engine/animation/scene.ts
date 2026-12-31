import { brightness, inputLevel, ramp, type Mapping } from "../layout.ts"
import type { Color as LampColor } from "../color.ts"
import { clamp } from "../math.ts"
import type { Frame } from "../timing.ts"
import { at, blend, interpolate, split, type Points } from "./bernstein.ts"
import { black, forLamp, hsb, intensity, kelvin, peak, xy, type Color } from "./color.ts"

/** One aligned, absolute-time interval in the trusted engine. */
export interface SceneCurve {
  readonly start: number
  readonly duration: number
  readonly points: Points<Color>
  readonly mapping?: Mapping
  readonly level?: number
  readonly continuous?: boolean
  readonly entry?: Entry
  readonly pulse?: readonly [number, number]
}

export function levelOf(color: Color, mapping?: Mapping) {
  const level = intensity(color)
  return mapping ? brightness(ramp(mapping), level) / 255 : level
}

export function colorAt(c: SceneCurve, now: number) {
  const t = c.duration ? (now - c.start) / c.duration : 1
  return at(compose(c), t)
}

/** A finished animation holds its own final value, even under another owner. */
function controls(c: SceneCurve, start: number, end: number): Points<Color> {
  const stop = c.start + c.duration
  if (start >= stop) return [c.points.at(-1)!]
  let points = c.points
  if (start > c.start) points = split(points, (start - c.start) / c.duration)[1]
  if (end < stop) points = split(points, clamp((end - start) / (stop - start)))[0]
  return points
}

export function portion(c: SceneCurve, start: number, end: number): SceneCurve {
  const pulse = c.pulse
  const weight = (t: number) => (t - c.start) / c.duration
  return {
    ...c,
    start,
    duration: end - start,
    points: controls(c, start, end),
    pulse: pulse && [at(pulse, weight(start)), at(pulse, weight(end))],
  }
}

export interface Entry {
  readonly start: number
  readonly end: number
  readonly from: Color
  readonly origins?: Readonly<Record<string, Color>>
}

function weightAt(entry: Entry, t: number) {
  return clamp((t - entry.start) / (entry.end - entry.start))
}

// Compose before applying the output ramp. A physical origin already includes
// adaptive adjustment, so only adjust the incoming light in that case.
export function compose(
  curve: SceneCurve,
  adjust: (points: Points<Color>) => Points<Color> = (p) => p,
  origin?: Color,
): Points<Color> {
  const { entry, pulse, start, duration } = curve
  let points = curve.points
  // Scale only the incoming cue. Linear intensity is cubic in Oklab.
  if (curve.level !== undefined && curve.level !== 1)
    points = blend([black], points, [Math.cbrt(curve.level)])
  if (entry) {
    if (origin) points = adjust(points)
    points = blend([origin ?? entry.from], points, [
      weightAt(entry, start),
      weightAt(entry, start + duration),
    ])
  }
  if (pulse) {
    const white: Points<Color> = [kelvin(2700)]
    points = blend(points, origin ? adjust(white) : white, pulse)
  }
  return origin ? points : adjust(points)
}

function atLevel(c: Color, level: number): Color {
  // Keep the original Oklab point when no brightness override is needed.
  if (level === intensity(c)) return c
  c = forLamp(c).color
  const value = peak(c)
  return level && value > 0 ? interpolate(black, c, Math.cbrt(level / value)) : black
}

/** Freeze the unadjusted light once, before replacing the outgoing request. */
export function currentColor({ sceneColor, color, level }: Frame, mapping?: Mapping): Color {
  // Entry is mixed before the composite ramp. Recover its input level so
  // switching between two mapped scenes does not dim the source twice.
  level = inputLevel(level, mapping)
  if (!level) return black
  if (sceneColor && peak(sceneColor) > 0) return atLevel(sceneColor, level)
  return tintColor(color, level)
}

export function tintColor(color: LampColor, level = 1): Color {
  if (typeof color === "number") return kelvin(clamp(color, 1000, 10000), level)
  if ("x" in color) return xy(color.x, color.y, level)
  return hsb(color[0], color[1] / 100, level)
}

/** The entry clock spans cue boundaries, including a final held endpoint. */
export function crossfade(base: SceneCurve, entry: Entry, now: number): SceneCurve {
  const stop = base.start + base.duration
  const end = stop > now ? Math.min(stop, entry.end) : entry.end
  return { ...portion(base, now, end), continuous: true, entry }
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
  return { ...portion(base, now, end), pulse: [weight(now), weight(end)] }
}
