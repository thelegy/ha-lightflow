import { adjustColor, asXY, evaluate, type Color, type Curve } from "./color.ts"
import { clamp } from "./math.ts"
import type { Mapping } from "./layout.ts"

export interface Member {
  readonly id: string
  readonly kind: "fade" | "dimmer" | "binary"
  readonly mapping?: Mapping
  readonly kelvin?: readonly [min: number, max: number]
  readonly chromatic?: boolean
  readonly xy?: boolean
  readonly available?: boolean
  readonly on: boolean
  readonly brightness?: number
  readonly color?: Color
}

export interface Lamp {
  readonly members: readonly Member[]
  readonly defaultTransition?: number
  readonly fadeLimit?: number
  readonly joinTime?: number
  readonly circadian?: boolean
  readonly dimToWarm?: boolean
  readonly daylightCurve?: Curve
  readonly dimmingCurve?: Curve
  /** Degrees or ordered [monotonic seconds, degrees] forecast samples. */
  readonly sun?: number | readonly (readonly [at: number, elevation: number])[] | null
}

export interface Command {
  readonly id: string
  readonly brightness: number
  readonly color: Color | null
  readonly duration: number
}

export function memberColor(member: Member, color: Color | null): Color | null {
  if (member.kind === "binary" || color === null) return null
  if (typeof color === "number" && member.kelvin) return clamp(color, ...member.kelvin)
  // Dispatch in the same coordinates used to predict and interrupt the fade.
  if (member.xy) return asXY(color)
  return member.chromatic ? color : null
}

function elevation(sun: Lamp["sun"], at: number): number | undefined {
  if (typeof sun === "number") return sun
  if (!sun?.length) return
  let [start, a] = sun[0]!
  if (at <= start) return a
  for (let i = 1; i < sun.length; i++) {
    const [end, b] = sun[i]!
    if (at === end) return b
    if (at < end) return a + (b - a) * ((at - start) / (end - start))
    start = end
    a = b
  }
  return a
}

export function adjustments(lamp: Lamp, now: number, forecast?: Set<number>) {
  const { sun, circadian = true, dimToWarm = circadian } = lamp
  const adaptive = circadian || dimToWarm
  function factors(level: number, duration: number): [number, number] {
    if (circadian) forecast?.add(now + duration)
    const angle = elevation(sun, now + duration)
    const daylight = angle === undefined ? 0.5 : clamp((angle + 6) / 36)
    return [
      circadian ? evaluate(lamp.daylightCurve, daylight) : 1,
      dimToWarm ? evaluate(lamp.dimmingCurve, level) : 1,
    ]
  }
  function colorAt(base: Color, level: number, duration: number): Color {
    return adjustColor(base, ...factors(level, duration))
  }
  function whiteAt(level: number, duration: number) {
    const [day, dim] = factors(level, duration)
    return 2000 + (700 + 2300 * day) * dim
  }
  return { circadian, adaptive, colorAt, whiteAt, sunAvailable: elevation(sun, now) !== undefined }
}

export type Adjustments = ReturnType<typeof adjustments>
