/** JSON boundary of the packaged engine. Only the host sees HA IDs and wall time. */
import { asHS, type Color } from "./color.ts"
import { step, type Event, type State } from "./controller.ts"
import { compositeLevel, mapComposite, type Mapping } from "./layout.ts"
import { clamp, round } from "./math.ts"
import type { Lamp } from "./output.ts"
import { estimate, preferences, type Intent } from "./requests.ts"
import type { Track } from "./timing.ts"

type Job =
  | {
      type: "step"
      state: State | null
      lamp: Lamp
      now: number
      event: Event
      at?: number
      failed?: string[]
      kelvin?: [number, number]
      chromatic: boolean
    }
  | {
      type: "map"
      members: { id: string; mapping: Mapping }[]
      now: number
      from: number
      to: number
      duration: number
      previous: Track<number> | null
    }
  | {
      type: "seed"
      members: { intent: Intent; mapping: Mapping }[]
      at: number
      takeover: boolean
    }

function dashboard(state: State, { lamp, kelvin, chromatic }: Extract<Job, { type: "step" }>) {
  const { color, colorOwner } = state.frame
  const adaptive = (lamp.circadian ?? true) || lamp.dimToWarm
  const white = typeof color === "number" && (adaptive || colorOwner) ? color : null
  if (chromatic && typeof color !== "number") return { mode: "hs", color: asHS(color) }
  if (kelvin) return { mode: "color_temp", color: white && clamp(white, ...kelvin) }
  if (chromatic) return { mode: "hs", color: white && asHS(white) }
  return { mode: "brightness" }
}

function stored(intent: Intent) {
  function target(value?: { level?: number; color?: Color }) {
    return value && { level: value.level ?? null, color: value.color ?? null }
  }
  const { lastLevel, base, manual, held, blackouts, scene } = preferences(intent)
  return {
    last_level: lastLevel,
    base: target(base),
    manual: target(manual),
    steady: target(held),
    blackouts,
    scene: scene && { key: scene.key, preset: scene.effect },
  }
}

function run(job: Job) {
  if (job.type === "map") {
    const { ramp, targets } = mapComposite(
      job.members,
      job.now,
      job.from,
      job.to,
      job.duration,
      job.previous,
    )
    return {
      ramp,
      targets: targets.map(({ level, switchAt }) => ({ brightness: round(level * 255), switchAt })),
    }
  }
  if (job.type === "seed") {
    const mode = job.takeover ? "takeover" : "scene"
    return {
      level: compositeLevel(
        job.members.map(({ intent, mapping }) => ({
          mapping,
          level: estimate(intent, job.at, mode).level,
        })),
      ),
    }
  }

  const { lamp, now, event, failed } = job
  let before = job.state
  if (failed?.length)
    before = step(before, lamp, job.at ?? now, { type: "failed", ids: failed }).state
  // Endpoint times depend on the winning tracks, never on the sun's angle.
  // Ask for exactly those samples before committing this pure computation.
  const forecast = typeof lamp.sun === "number" ? new Set<number>() : undefined
  const { state, commands } = step(before, lamp, now, event, { forecast, at: job.at })
  if (forecast?.size) return { forecast: [...forecast].sort((a, b) => a - b) }
  return {
    state,
    commands,
    display: state.frame === before?.frame ? undefined : dashboard(state, job),
    stored: state.managed ? stored(state.intent) : undefined,
  }
}

export function processBatch(input: string): string {
  const jobs: Job[] = JSON.parse(input)
  return JSON.stringify(
    jobs.map((job) => {
      try {
        return run(job)
      } catch (error) {
        // Only our range checks have messages intended for the caller.
        return { error: error instanceof RangeError ? error.message : "Invalid engine input" }
      }
    }),
  )
}
