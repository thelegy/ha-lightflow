import { interpolate } from "./animation/bernstein.ts"
import { hueSaturation, kelvin, type Color as AnimationColor } from "./animation/color.ts"
import { colorAt, currentColor, levelOf, type SceneCurve } from "./animation/scene.ts"
import { DEFAULT_WHITE, type Color } from "./color.ts"
import type { Mapping } from "./layout.ts"
import { deadline } from "./math.ts"
import { nativeColor } from "./native.ts"

const priority = {
  base: 0,
  scene: 20,
  motion: 40,
  manual: 60,
  notification: 80,
  blackout: 100,
}
export type Source = keyof typeof priority
export interface Track {
  readonly start: number
  readonly points: readonly (readonly [offset: number, level: number])[]
}
export type Level = number | Track

export function rampTrack(start: number, from: number, to: number, duration: number): Track {
  return {
    start,
    points: [
      [0, from],
      [duration, to],
    ],
  }
}

export function fade(start: number, from: number, to: number, duration: number): Level {
  return duration > 0 && from !== to ? rampTrack(start, from, to, duration) : to
}

export function destination(level: Level): number {
  return typeof level === "number" ? level : level.points.at(-1)![1]
}

export interface Demand {
  readonly curve?: SceneCurve
  readonly pulse?: Track
  readonly key: string
  readonly source: Source
  readonly level?: Level
  /** A manual fade can start from a different level on non-animated outputs. */
  readonly steadyLevel?: Level
  readonly switchAt?: number
  readonly color?: Color
  readonly tint?: {
    start: number
    end: number
    from: Color
    destination?: { level: number; color: Color }
    origins?: Readonly<Record<string, Color | null>>
  }
  readonly until?: number
}

export type Frame = ReturnType<typeof baseline> & { readonly pulseUntil?: number }

interface Pulse {
  key: string
  weight: Track
  until: number
  mapping?: Mapping
}

export interface Winners {
  level?: Demand
  color?: Demand
  pulse?: Pulse
}

export function sample(level: Level, now: number): [number, number] {
  if (typeof level === "number") return [level, Infinity]
  const { start, points } = level
  const phase = now - start
  for (let i = 1; i < points.length; i++) {
    const [end, b] = points[i]!
    const boundary = now + (end - phase)
    if (boundary > now) {
      const [t, a] = points[i - 1]!
      const ratio = Math.max(0, phase - t) / (end - t)
      return [a + (b - a) * ratio, boundary]
    }
  }
  return [destination(level), Infinity]
}

// Walk in creation order. Replacing a request in place keeps its tie position.
export function winners(demands: readonly Demand[], now: number): Winners {
  let pulse: Pulse | undefined
  let mapping: Mapping | undefined
  let level: Demand | undefined
  let color: Demand | undefined
  for (const demand of demands) {
    if (now >= (demand.until ?? Infinity)) continue
    if (demand.pulse && demand.until !== undefined) {
      pulse = { key: demand.key, weight: demand.pulse, until: demand.until }
      continue
    }
    if (demand.curve) mapping = demand.curve.mapping
    const rank = priority[demand.source]
    if ((demand.curve || demand.level !== undefined) && (!level || rank >= priority[level.source]))
      level = demand
    if ((demand.curve || demand.color !== undefined) && (!color || rank >= priority[color.source]))
      color = demand
  }
  if (level && priority[level.source] > priority.notification) pulse = undefined
  if (pulse) pulse.mapping = mapping
  return { level, color, pulse }
}

export function baseline(
  { level: owner, color: tintOwner }: Winners,
  now: number,
  scene?: AnimationColor,
) {
  const curve = owner?.curve ?? tintOwner?.curve
  const value = scene ?? (curve && colorAt(curve, now))
  const end = curve && curve.start + curve.duration > now ? curve.start + curve.duration : Infinity
  const [level, levelEnd] =
    owner?.curve && value
      ? [levelOf(value, owner.curve.mapping), end]
      : sample(owner?.level ?? 0, now)
  const color =
    tintOwner?.curve && value ? hueSaturation(value) : (tintOwner?.color ?? DEFAULT_WHITE)
  const colorEnd = tintOwner?.curve ? end : Infinity
  // An inherited hue track cannot wake a lamp held at zero.
  const boundary = level === 0 && levelEnd === Infinity ? Infinity : Math.min(levelEnd, colorEnd)
  return {
    level,
    color,
    sceneColor: tintOwner?.curve ? value : undefined,
    owner: owner?.key ?? null,
    colorOwner: tintOwner?.key ?? null,
    wake: deadline(Math.min(boundary, owner?.until ?? Infinity, tintOwner?.until ?? Infinity)),
    animated: Number.isFinite(boundary),
  } as const
}

// A manual tint normally travels in one native command. Keep its unadjusted
// trajectory available when a mix or a replacement needs an intermediate color.
export function liveColor(owner: Demand | undefined, color: Color, now: number) {
  const tint = owner?.tint
  if (!tint || now >= tint.end) return color
  const xy = typeof color === "object" && "x" in color
  return nativeColor({ xy }, tint.from, color, (now - tint.start) / (tint.end - tint.start))!
}

export const NOTIFICATION_WHITE = kelvin(2700)

/** Sample the two winning channels before applying the notification weight. */
export function resolve(
  owners: Winners,
  now: number,
  scene?: AnimationColor,
  white = NOTIFICATION_WHITE,
  nativeTint?: Color,
): Frame {
  const { level, color, pulse } = owners
  if (!pulse) return baseline(owners, now, scene)
  const curve = level?.curve ?? color?.curve
  const point = scene ?? (curve && colorAt(curve, now))
  const base = baseline(owners, now, point)
  const [amount, end] = sample(pulse.weight, now)
  const tint = nativeTint ?? liveColor(color, base.color, now)
  const tintEnd = color?.tint?.end
  const wake = Math.min(
    end,
    base.wake ?? Infinity,
    tintEnd !== undefined && now < tintEnd ? tintEnd : Infinity,
  )
  const frame = {
    ...base,
    color: tint,
    owner: pulse.key,
    colorOwner: pulse.key,
    pulseUntil: pulse.until,
    wake: deadline(wake),
    animated: true,
  }
  // At zero weight keep exact native coordinates, including kelvin and xy.
  if (!amount) return frame
  // Scene levels are still in input space. Undo the composite ramp only
  // for a wrapper level, so calibration applies once after mixing.
  const input =
    level?.curve && point
      ? (base.sceneColor ?? currentColor({ ...frame, level: levelOf(point) }))
      : currentColor(frame, pulse.mapping)
  const value = interpolate(input, white, amount)
  return {
    ...frame,
    level: levelOf(value, pulse.mapping),
    color: hueSaturation(value),
    sceneColor: value,
  }
}

export function segment(
  now: number,
  owners: Winners,
  frame: Frame,
  knots: Iterable<number>,
  limit: number,
) {
  let end = frame.wake ?? Infinity
  if (!frame.animated) return { end, level: frame.level, color: frame.color }
  // Keep the outgoing winners at expiry. The next step resolves their successors.
  end = Math.min(end, now + limit)
  let target = resolve(owners, end)
  const delta = target.level - frame.level
  if (delta) {
    const duration = end - now
    for (const knot of knots) {
      const at = now + (duration * (knot - frame.level)) / delta
      if (now + 1e-8 < at && at < end) end = at
    }
    target = resolve(owners, end)
  }
  return { end, level: target.level, color: target.color }
}
