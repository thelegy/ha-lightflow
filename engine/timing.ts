import { interpolate } from "./animation/bernstein.ts"
import { hueSaturation, kelvin } from "./animation/color.ts"
import { colorAt, currentColor, levelOf, type SceneCurve } from "./animation/scene.ts"
import { DEFAULT_WHITE, type Color } from "./color.ts"
import type { Mapping } from "./layout.ts"
import { deadline } from "./math.ts"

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
  /** Manual tint while the scene independently supplies brightness. */
  readonly colorEnd?: number
  readonly until?: number
}

export type Frame = ReturnType<typeof resolve>

export interface Pulse {
  key: string
  weight: Track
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
    if (demand.pulse) {
      pulse = { key: demand.key, weight: demand.pulse }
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

export function resolve({ level: owner, color: tintOwner }: Winners, now: number) {
  const curve = owner?.curve ?? tintOwner?.curve
  const value = curve && colorAt(curve, now)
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

export const NOTIFICATION_WHITE = kelvin(2700)

/** Unadjusted preview for estimates and diagnostics. Device plans use native transitions. */
export function preview(owners: Winners, now: number, base = resolve(owners, now)): Frame {
  const { pulse, level } = owners
  if (!pulse) return base
  const [amount, end] = sample(pulse.weight, now)
  const frame = {
    ...base,
    owner: pulse.key,
    colorOwner: pulse.key,
    wake: deadline(Math.min(end, base.wake ?? Infinity)),
    animated: true,
  }
  if (!amount) return frame
  // Scene levels are still in input space. Undo the composite ramp only
  // for a wrapper level, so calibration applies once after mixing.
  const input = level?.curve
    ? (base.sceneColor ?? currentColor({ ...base, level: levelOf(colorAt(level.curve, now)) }))
    : currentColor(base, pulse.mapping)
  const value = interpolate(input, NOTIFICATION_WHITE, amount)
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
