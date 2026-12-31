/** JSON boundary of the packaged engine. Only the host sees HA IDs and wall time. */
import { asHS, DEFAULT_WHITE, type Color } from "./color.ts"
import { step, type Event, type State } from "./controller.ts"
import { mapComposite, type GroupEdit } from "./layout.ts"
import { clamp } from "./math.ts"
import type { Lamp } from "./output.ts"
import { active, steady, type Target } from "./requests.ts"
import { destination, winners, type Demand } from "./timing.ts"

type Input = { base: Target; manual?: Target; last_level: number }

type Job =
  | {
      type: "step"
      state: State | null
      lamp: Lamp
      input: Input
      now: number
      event:
        | Exclude<Event, { type: "restore" }>
        | Omit<Extract<Event, { type: "restore" }>, "base" | "manual">
      at?: number
      failed?: string[]
      kelvin?: [number, number]
      chromatic: boolean
    }
  | ({ type: "map" } & GroupEdit)

type StepJob = Extract<Job, { type: "step" }>

function swatch(selected: Color | undefined, { lamp, kelvin, chromatic }: StepJob) {
  const color = selected ?? DEFAULT_WHITE
  const adaptive = (lamp.circadian ?? true) || lamp.dimToWarm
  const white = typeof color === "number" && (adaptive || selected !== undefined) ? color : null
  if (chromatic && typeof color !== "number") return { mode: "hs", color: asHS(color) }
  if (kelvin) {
    const value = white && clamp(white, ...kelvin)
    return { mode: "color_temp", color: value }
  }
  if (chromatic) return { mode: "hs", color: white && asHS(white) }
  return { mode: "brightness" }
}

// Keep motion and blackout visible. Scenes and pulses may wake the lamp,
// but their animated values must never become the basis for a brightness step.
function dashboard(state: State, job: StepJob, base: Target) {
  const { input, now } = job
  const demands = active(state.intent, now)
  const { level, color } = winners(steady(demands), now)
  const playing = demands.some(
    (d) => d.key === state.frame.owner && (d.source === "scene" || d.source === "notification"),
  )
  function target(owner?: Demand) {
    if (owner?.key === "manual" && input.manual) return input.manual
    if (owner?.key === "base") return base
    return owner
  }
  const value = destination(target(level)?.level ?? 0)
  return {
    level: playing && !value ? input.last_level : value,
    ...swatch(target(color)?.color, job),
  }
}

function run(job: Job) {
  if (job.type === "map") return mapComposite(job)
  const { lamp, now, event, state: before, at, failed, input } = job
  const edit =
    event.type === "manual" && event.changed
      ? { ...event, ...input.manual }
      : event.type === "restore"
        ? { ...event, base: input.base, manual: input.manual }
        : event
  // Endpoint times depend on the winning tracks, never on the sun's angle.
  // Ask for exactly those samples before committing this pure computation.
  const forecast = typeof lamp.sun === "number" ? new Set<number>() : undefined
  const { state, commands } = step(before, lamp, now, edit, { forecast, at, failed })
  if (forecast?.size) return { forecast: [...forecast].sort((a, b) => a - b) }
  const adopted = state.intent.requests.find((d) => d.key === "base")!
  const base = { level: adopted.level as number, color: adopted.color }
  const adoption =
    !state.managed || (input.base.color === undefined && base.color !== undefined)
      ? base
      : undefined
  return {
    state,
    commands,
    display:
      state.frame === before?.frame ? undefined : dashboard(state, job, adoption ?? input.base),
    adoption,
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
