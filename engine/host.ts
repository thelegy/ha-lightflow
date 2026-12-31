/** JSON boundary of the packaged engine. Only the host sees HA IDs and wall time. */
import { asHS, DEFAULT_WHITE, type Color } from "./color.ts"
import { step, type Event, type State } from "./controller.ts"
import { mapComposite, type GroupEdit } from "./layout.ts"
import { clamp } from "./math.ts"
import type { Lamp } from "./output.ts"
import { active, type Target } from "./requests.ts"
import { sample, winners } from "./timing.ts"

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
        | { type: "restore"; blackouts?: string[]; defer?: boolean }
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

// Project automation onto the controls without sampling a scene curve.
// A scene started from off shows the remembered on level so HA exposes its picker.
function dashboard(state: State, job: StepJob, base: Target) {
  const { input, now } = job
  const demands = active(state.intent, now).filter((d) => d.source !== "scene")
  const { level, color } = winners(demands, now)
  const manual = input.manual
  const playing = state.intent.scene && state.frame.owner === state.intent.scene.key
  const value =
    level?.key === "manual" && manual
      ? manual.level
      : level?.key === "base"
        ? base.level
        : sample(level?.level ?? 0, now)[0]
  const selected =
    color?.key === "manual" && manual
      ? manual.color
      : color?.key === "base"
        ? base.color
        : color?.color
  return {
    level: playing && !value ? input.last_level : (value ?? 0),
    ...swatch(selected, job),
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
