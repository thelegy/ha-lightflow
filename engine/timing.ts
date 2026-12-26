import { asXY, DEFAULT_WHITE, type Color } from "./color.ts"
import { deadline, mod, round } from "./math.ts"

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

interface ColorFade {
  readonly start: number
  readonly duration: number
  readonly initial: Color
  readonly target: Color
  readonly hue: boolean
}

export interface Demand {
  readonly key: string
  readonly source: Source
  readonly level?: Level
  /** A manual fade can start from a different level on non-animated outputs. */
  readonly steadyLevel?: Level
  readonly switchAt?: number
  readonly color?: Color | ColorFade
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

function tint(color: NonNullable<Demand["color"]>, now: number): [Color, number] {
  if (typeof color === "number" || !("start" in color)) return [color, Infinity]
  const { start, duration, initial, target } = color
  const end = start + duration
  if (now >= end) return [target, Infinity]
  const t = Math.max(0, (now - start) / duration)
  if (typeof initial === "number" && typeof target === "number") {
    return [round(1 / ((1 - t) / initial + t / target)), end]
  }
  if (color.hue && Array.isArray(initial) && Array.isArray(target)) {
    const arc = mod(target[0] - initial[0] + 180, 360) - 180
    return [[mod(initial[0] + arc * t, 360), initial[1] + (target[1] - initial[1]) * t], end]
  }
  const a = asXY(initial),
    b = asXY(target)
  return [{ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t }, end]
}

// Walk in creation order. Replacing a request in place keeps its tie position.
export function winners(demands: readonly Demand[], now: number) {
  let level: Demand | undefined
  let color: Demand | undefined
  for (const demand of demands) {
    if (now >= (demand.until ?? Infinity)) continue
    const rank = priority[demand.source]
    if (demand.level !== undefined && (!level || rank >= priority[level.source])) level = demand
    if (demand.color !== undefined && (!color || rank >= priority[color.source])) color = demand
  }
  return { level, color }
}

export type Winners = ReturnType<typeof winners>

export function resolve({ level: owner, color: tintOwner }: Winners, now: number) {
  const [level, levelEnd] = sample(owner?.level ?? 0, now)
  const [color, colorEnd] = tint(tintOwner?.color ?? DEFAULT_WHITE, now)
  // An inherited hue track cannot wake a lamp held at zero.
  const boundary = level === 0 && levelEnd === Infinity ? Infinity : Math.min(levelEnd, colorEnd)
  return {
    level,
    color,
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
