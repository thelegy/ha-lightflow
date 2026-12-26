import { clamp, deadline, round } from "./math.ts"
import { sample, track, type Level, type Track } from "./timing.ts"

type Knot = readonly [input: number, output: number]

/** Percentages, including the interior knots retained on migrated lamps. */
export interface Mapping {
  readonly start?: number
  readonly end?: number
  readonly maximum?: number
  readonly points?: readonly Knot[]
  readonly threshold?: number
}

export function ramp(mapping: Mapping = {}): Knot[] {
  return [
    [(mapping.start ?? 0) / 100, 0],
    ...(mapping.points ?? []).map(([x, y]): Knot => [x / 100, y / 100]),
    [(mapping.end ?? 100) / 100, (mapping.maximum ?? 100) / 100],
  ]
}

export function boundaries(curve: Knot[]): number[] {
  return curve.map(([x]) => x).filter((x) => x > 0 && x < 1)
}

export function brightness(curve: Knot[], level: number): number {
  for (let i = 1; i < curve.length; i++) {
    const [end, high] = curve[i]!
    if (level < end) {
      const [start, low] = curve[i - 1]!
      const fraction = Math.max(0, (level - start) / (end - start))
      // Remove noise from fractional ramp endpoints before rounding half steps.
      return round(round(255 * (low + (high - low) * fraction), 10))
    }
  }
  return round(255 * curve.at(-1)![1])
}

function lowerBound(size: number, enough: (index: number) => boolean) {
  let lo = 0,
    hi = size
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2)
    if (enough(mid)) hi = mid
    else lo = mid + 1
  }
  return lo
}

// Adoption searches hardware steps. An exact tie goes to the higher step.
export function adopt(observed: { curve: Knot[]; brightness: number }[]): number {
  const measured = observed.reduce((sum, item) => sum + item.brightness, 0)
  const output = (step: number) =>
    observed.reduce((sum, item) => sum + brightness(item.curve, step / 255), 0)
  let step = Math.min(
    255,
    lowerBound(256, (i) => output(i) >= measured),
  )
  if (step && measured - output(step - 1) < output(step) - measured) step--
  return step / 255
}

// For a shared animation seed, invert between exact knots instead of rounding
// the group level to a hardware step (e.g. retain 50% at a handoff).
export function compositeLevel(members: readonly { mapping?: Mapping; level: number }[]): number {
  const curves = members.map((m) => ramp(m.mapping))
  const measured = members.reduce((sum, m) => sum + round(m.level * 255), 0)
  const knots = [...new Set([0, 1, ...curves.flatMap(boundaries)])].sort((a, b) => a - b)
  const output = (level: number) => curves.reduce((sum, c) => sum + brightness(c, level), 0)
  const i = lowerBound(knots.length, (j) => output(knots[j]!) >= measured)
  if (i === 0) return 0
  if (i === knots.length) return 1
  const left = knots[i - 1]!,
    right = knots[i]!
  const low = output(left),
    high = output(right)
  return left + ((right - left) * (measured - low)) / (high - low)
}

// Project a single linear cue into one wrapper's brightness space.
export function project(mapping: Mapping, level: Level): Level {
  const curve = ramp(mapping)
  const mapped = (x: number) => brightness(curve, x) / 255
  if (typeof level === "number") return mapped(level)
  const first = level.points[0]![1],
    [duration, last] = level.points.at(-1)!
  const points: Knot[] = [[0, mapped(first)]]
  for (const knot of boundaries(curve)) {
    const offset = duration * ((knot - first) / (last - first))
    if (offset > 0 && offset < duration) points.push([offset, mapped(knot)])
  }
  points.push([duration, mapped(last)])
  return track(
    level.start,
    points.sort(([a], [b]) => a - b),
  )
}

export function binary(mapping: Mapping | undefined, now: number, level: Level): [number, number] {
  const threshold = (mapping?.threshold ?? 0) / 100
  const on = (value: number) => value > 0 && round(255 * value) >= round(255 * threshold)
  if (typeof level !== "number") {
    const start = level.points[0]![1],
      [duration, end] = level.points.at(-1)!
    if (on(start) !== on(end)) {
      const crossing = level.start + duration * clamp((threshold - start) / (end - start))
      if (now < crossing) return [on(start) ? 255 : 0, crossing]
    }
    level = end
  }
  return [on(level) ? 255 : 0, Infinity]
}

/** Forward a group edit. Pass the previous ramp only while every wrapper still follows it. */
export function mapComposite(
  members: readonly { id: string; mapping?: Mapping }[],
  now: number,
  from: number,
  to: number,
  duration: number,
  previous?: Track<number> | null,
) {
  if (previous && now < previous.start + previous.points.at(-1)![0]) {
    from = sample(previous, now)[0]
  }
  const motion = duration
    ? track<number>(now, [
        [0, from],
        [duration, to],
      ])
    : null
  const targets = members.map(({ id, mapping }) => {
    if (mapping?.threshold !== undefined) {
      const [value] = binary(mapping, now, to)
      const crossing = motion ? deadline(binary(mapping, now, motion)[1]) : null
      return { id, level: value / 255, switchAt: crossing }
    }
    return { id, level: brightness(ramp(mapping), to) / 255, switchAt: null }
  })
  return { ramp: motion, targets }
}
