/** JSON boundary of the packaged engine. Only the host sees HA IDs and wall time. */
import { temperature } from "./animation/render.ts"
import { asHS } from "./color.ts"
import { step, type Event, type State } from "./controller.ts"
import { mapComposite, type GroupEdit } from "./layout.ts"
import { clamp } from "./math.ts"
import type { Lamp } from "./output.ts"
import { preferences } from "./requests.ts"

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
  | ({ type: "map" } & GroupEdit)

function dashboard(state: State, { lamp, kelvin, chromatic }: Extract<Job, { type: "step" }>) {
  const { color, colorOwner, sceneColor } = state.frame
  const adaptive = (lamp.circadian ?? true) || lamp.dimToWarm
  const white = typeof color === "number" && (adaptive || colorOwner) ? color : null
  if (chromatic && typeof color !== "number") return { mode: "hs", color: asHS(color) }
  if (kelvin) {
    const value = sceneColor ? temperature(sceneColor, kelvin) : white && clamp(white, ...kelvin)
    return { mode: "color_temp", color: value }
  }
  if (chromatic) return { mode: "hs", color: white && asHS(white) }
  return { mode: "brightness" }
}

function run(job: Job) {
  if (job.type === "map") return mapComposite(job)
  const { lamp, now, event, state: before, at, failed } = job
  // Endpoint times depend on the winning tracks, never on the sun's angle.
  // Ask for exactly those samples before committing this pure computation.
  const forecast = typeof lamp.sun === "number" ? new Set<number>() : undefined
  const { state, commands } = step(before, lamp, now, event, { forecast, at, failed })
  if (forecast?.size) return { forecast: [...forecast].sort((a, b) => a - b) }
  return {
    state,
    commands,
    display: state.frame === before?.frame ? undefined : dashboard(state, job),
    stored: state.managed ? preferences(state.intent) : undefined,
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
