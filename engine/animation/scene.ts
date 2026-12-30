import { brightness, ramp, type Mapping } from "../layout.ts"
import type { Color as LampColor } from "../color.ts"
import { clamp } from "../math.ts"
import type { Frame } from "../timing.ts"
import { at, blend, interpolate, split, type Points } from "./bernstein.ts"
import { black, hsb, intensity, kelvin, peak, xy, type Color } from "./color.ts"

/** One aligned, absolute-time interval in the trusted engine. */
export interface SceneCurve {
  readonly start: number
  readonly duration: number
  readonly points: Points<Color>
  readonly mapping?: Mapping
  // A nonlinear composite mapping must precede entry and any overlaid pulse.
  readonly composite?: { mapping: Mapping; entry?: Entry; pulse?: Points<number> }
  readonly continuous?: boolean
}

export function levelOf(color: Color, mapping?: Mapping) {
  const level = intensity(color)
  return mapping ? brightness(ramp(mapping), level) / 255 : level
}

export function colorAt(c: SceneCurve, now: number) {
  const t = c.duration ? (now - c.start) / c.duration : 1
  const color = at(c.points, t)
  if (!c.composite) return color
  const { mapping, entry, pulse } = c.composite
  const target = atLevel(color, levelOf(color, mapping))
  const mixed = entry ? interpolate(entry.from, target, weightAt(entry, now)) : target
  return pulse ? interpolate(mixed, kelvin(2700), at(pulse, t)) : mixed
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

export interface Entry {
  readonly start: number
  readonly end: number
  readonly from: Color
}

function weightAt(entry: Entry, t: number) {
  return clamp((t - entry.start) / (entry.end - entry.start))
}

function atLevel(c: Color, level: number): Color {
  // Keep the original Oklab point when no brightness override is needed.
  if (level === intensity(c)) return c
  const value = peak(c)
  return level && value > 0 ? interpolate(black, c, Math.cbrt(level / value)) : black
}

/** Freeze the unadjusted light once, before replacing the outgoing request. */
export function currentColor({ sceneColor, color, level }: Frame): Color {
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
  const target = portion(base, now, end)
  const curve = { start: now, duration: end - now, continuous: true }
  if (base.mapping) return { ...curve, points: target, composite: { mapping: base.mapping, entry } }
  const points = blend([entry.from], target, [weightAt(entry, now), weightAt(entry, end)])
  return { ...curve, points }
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
  const pulse: Points<number> = [weight(now), weight(end)]
  const points = portion(base, now, end)
  const curve = { start: now, duration: end - now }
  const composite = base.composite ?? (base.mapping && { mapping: base.mapping })
  if (composite) return { ...curve, points, composite: { ...composite, pulse } }
  return { ...curve, points: blend(points, [kelvin(2700)], pulse) }
}
