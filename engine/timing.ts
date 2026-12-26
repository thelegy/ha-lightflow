import { asXY, DEFAULT_WHITE, sameColor, type Color, type HS } from "./color.ts"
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
type Point<T> = readonly [offset: number, value: T]
export interface Track<T extends number | HS> {
  readonly start: number
  readonly points: readonly Point<T>[]
  readonly loop: boolean
}

export function track<T extends number | HS>(
  start: number,
  points: readonly Point<T>[],
  loop = false,
): Track<T> {
  if (
    !Number.isFinite(start) ||
    points.length < 2 ||
    points[0]![0] !== 0 ||
    points.some(([time], i) => !Number.isFinite(time) || (i > 0 && time <= points[i - 1]![0])) ||
    (loop && !sameColor(points[0]![1], points.at(-1)![1]))
  )
    throw new RangeError("Expected increasing times from zero and a closed loop if repeating")
  return { start, points, loop }
}

export type Level = number | Track<number>

export function fade(start: number, from: number, to: number, duration: number): Level {
  return duration > 0 && from !== to
    ? track<number>(start, [
        [0, from],
        [duration, to],
      ])
    : to
}

export function destination(level: Level): number {
  return typeof level === "number" ? level : level.points.at(-1)![1]
}

interface ColorFade {
  readonly start: number
  readonly duration: number
  readonly initial: Color
  readonly target: Color
}

export interface Demand {
  readonly key: string
  readonly source: Source
  readonly level?: Level
  readonly color?: Color | Track<HS> | ColorFade
  readonly until?: number
}

export interface Frame {
  readonly level: number
  readonly color: Color
  readonly owner: string | null
  readonly colorOwner: string | null
  readonly wake: number | null
  readonly animated: boolean
}

function interpolate(a: number | HS, b: number | HS, ratio: number): number | HS {
  if (typeof a === "number" && typeof b === "number") return a + (b - a) * ratio
  if (typeof a === "number" || typeof b === "number") throw new TypeError("Mixed track")
  const arc = mod(b[0] - a[0] + 180, 360) - 180
  return [mod(a[0] + arc * ratio, 360), a[1] + (b[1] - a[1]) * ratio]
}

export function sample<T extends number | HS>(track: Track<T>, now: number): [T, number] {
  const { start, points, loop } = track
  const [duration, last] = points.at(-1)!
  let phase = now - start
  if (loop) {
    phase = mod(phase, duration)
    // Fractional offsets can round back to this same monotonic clock tick.
    if (now + (duration - phase) <= now) phase = 0
  }
  for (let i = 1; i < points.length; i++) {
    const [end, b] = points[i]!
    const boundary = now + (end - phase)
    if (boundary > now) {
      const [t, a] = points[i - 1]!
      return [interpolate(a, b, Math.max(0, phase - t) / (end - t)) as T, boundary]
    }
  }
  return [last, Infinity]
}

function tint(color: NonNullable<Demand["color"]>, now: number): [Color, number] {
  if (typeof color === "number" || !("start" in color)) return [color, Infinity]
  if ("points" in color) return sample(color, now)
  const { start, duration, initial, target } = color
  const end = start + duration
  if (now >= end) return [target, Infinity]
  const t = Math.max(0, (now - start) / duration)
  if (typeof initial === "number" && typeof target === "number") {
    return [round(1 / ((1 - t) / initial + t / target)), end]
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

type Winners = ReturnType<typeof winners>

export function resolve({ level: owner, color: tintOwner }: Winners, now: number): Frame {
  const brightness = owner?.level ?? 0
  const [level, levelEnd] =
    typeof brightness === "number" ? [brightness, Infinity] : sample(brightness, now)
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
