import { clamp, deadline, round } from "./math.ts"
import { rampTrack, sample, type Level, type Track } from "./timing.ts"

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

/** Recover an input level for blending a previously calibrated output. */
export function inputLevel(level: number, mapping?: Mapping) {
  if (!mapping) return level
  if (level <= 0) return 0
  const curve = ramp(mapping)
  // The first segment to reach a positive level is rising, even at a plateau.
  for (let i = 1; i < curve.length; i++) {
    const [end, high] = curve[i]!
    if (level > high) continue
    const [start, low] = curve[i - 1]!
    return start + ((level - low) / (high - low)) * (end - start)
  }
  return curve.at(-1)![0]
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
export interface GroupEdit {
  mappings: readonly Mapping[]
  now: number
  from: number
  to: number
  duration: number
  previous?: Track | null
}

export function mapComposite({ mappings, now, from, to, duration, previous }: GroupEdit) {
  if (previous && now < previous.start + previous.points.at(-1)![0]) {
    from = sample(previous, now)[0]
  }
  const motion = duration ? rampTrack(now, from, to, duration) : null
  const targets = mappings.map((mapping) => {
    if (mapping.threshold === undefined)
      return { brightness: brightness(ramp(mapping), to), switchAt: null }
    const [value] = binary(mapping, now, to)
    const switchAt = motion ? deadline(binary(mapping, now, motion)[1]) : null
    return { brightness: value, switchAt }
  })
  return { ramp: motion, targets }
}
