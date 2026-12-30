import { hueSaturation } from "./animation/color.ts"
import { colorAt, levelOf, notify, type SceneCurve } from "./animation/scene.ts"
import { DEFAULT_WHITE, type Color } from "./color.ts"
import { brightness, ramp } from "./layout.ts"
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
export function winners(
  demands: readonly Demand[],
  now: number,
): { level: Demand | undefined; color: Demand | undefined } {
  let level: Demand | undefined
  let color: Demand | undefined
  for (const demand of demands) {
    if (now >= (demand.until ?? Infinity)) continue
    const rank = priority[demand.source]
    if ((demand.curve || demand.level !== undefined) && (!level || rank >= priority[level.source]))
      level = demand
    if ((demand.curve || demand.color !== undefined) && (!color || rank >= priority[color.source]))
      color = demand
  }
  if (
    level?.source === "notification" &&
    color === level &&
    typeof level.level === "object" &&
    demands.some((d) => d.curve)
  ) {
    const base = winners(
      demands.filter((d) => d.source !== "notification"),
      now,
    )
    if (base.level?.curve && base.level === base.color) {
      const combined = { ...level, curve: notify(base.level.curve, level.level.start, now) }
      return { level: combined, color: combined }
    }
    // An override on either channel makes the pulse a standalone track.
    // Its two bookends are already wrapper levels, unlike the pulse peaks.
    const mapping = demands.find((d) => d.source === "scene")?.curve?.mapping
    if (mapping) {
      const scale = ramp(mapping)
      const maximum = brightness(scale, 1) / 255
      const points = level.level.points.map(
        ([t, value], i, all) =>
          [
            t,
            i === 0 || i === all.length - 1
              ? Math.min(value, maximum)
              : brightness(scale, value) / 255,
          ] as const,
      )
      level = { ...level, level: { ...level.level, points } }
    }
  }
  return { level, color }
}

export type Winners = ReturnType<typeof winners>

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
