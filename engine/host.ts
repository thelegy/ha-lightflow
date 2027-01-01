/** JSON boundary of the packaged engine. Only the host sees HA IDs and wall time. */
import { Playback, type Position, type Start } from "./animation/playback.ts"
import { collection, logs } from "./animation/sdk.ts"
import { asHS, DEFAULT_WHITE, type Color } from "./color.ts"
import { step, type Event, type State } from "./controller.ts"
import { mapComposite, type GroupEdit } from "./layout.ts"
import { clamp, deadline } from "./math.ts"
import type { Lamp } from "./output.ts"
import { active, steady, type Target } from "./requests.ts"
import { destination, winners, type Demand } from "./timing.ts"

type Input = { base: Target; manual?: Target; last_level: number }

const runs = new Map<string, Playback>()
type Snapshot = State & { playback?: Position }
export type Job =
  | Start
  | { type: "detach"; run: string; index: number }
  | { type: "discover"; source: string; label: string }
  | {
      type: "step"
      state: Snapshot | null
      lamp: Lamp
      input: Input
      now: number
      event:
        | Exclude<Event, { type: "restore" | "scene" | "cues" }>
        | (Omit<Extract<Event, { type: "scene" }>, "cues"> & { playback: Position })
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

// A color-only turn-on needs brightness only if the lamp would otherwise be off.
// Ignore pulses. Stopping a scene also restores the manual request's usual priority.
function needsLevel(state: State | null, at: number, stopScene?: boolean) {
  if (!state) return true
  const { intent } = state
  const demands = stopScene
    ? steady(active({ ...intent, scene: null }, at))
    : active(intent, at).filter((d) => d.source !== "notification")
  const { level } = winners(demands, at)
  return !level?.curve && !destination(level?.level ?? 0)
}

function run(job: Job) {
  if (job.type === "map") return mapComposite(job)
  if (job.type === "discover") {
    const { definitions } = collection(job.source, job.label)
    const ids = [...definitions.keys()].filter(
      (id) => id.trim() === id && /^(?:[^\p{C}\p{Z}]| ){1,128}$/u.test(id),
    )
    return { ids }
  }
  if (job.type === "start") {
    if ([...runs.values()].filter((run) => run.running).length >= 32)
      throw new RangeError("Too many simultaneous animations")
    runs.set(job.run, new Playback(job))
    return {}
  }
  if (job.type === "detach") {
    if (runs.get(job.run)?.detach(job.index)) runs.delete(job.run)
    return {}
  }
  return plan(job)
}

function plan(job: StepJob) {
  const { lamp, now, event, state: before, at, failed, input } = job
  if (before?.playback) {
    const { requests } = before.intent
    const current = runs.get(before.playback.run)?.current(before.playback)
    if (current) requests[requests.findIndex((d) => d.source === "scene")] = current
  }
  const position = event.type === "scene" ? event.playback : before?.playback
  const playback = position && runs.get(position.run)
  const due =
    position &&
    playback?.read(
      position,
      event.type === "scene" || event.type === "tick" ? (at ?? now) : -Infinity,
    )

  let edit: Event
  let recallLevel = false
  if (event.type === "scene") {
    if (!due) throw new RangeError("Animation stopped")
    edit = { ...event, cues: due.cues }
  } else if (event.type === "tick" && due?.cues.length) {
    edit = { type: "cues", key: before!.intent.scene!.key, cues: due.cues }
  } else if (event.type === "manual" && event.changed) {
    recallLevel =
      !event.changed.includes("level") && needsLevel(before, at ?? now, event.stopScene)
    if (recallLevel) input.manual = { ...input.manual, level: input.last_level }
    edit = {
      ...event,
      ...input.manual,
      changed: recallLevel ? ["color", "level"] : event.changed,
    }
  } else if (event.type === "restore") {
    edit = { ...event, base: input.base, manual: input.manual }
  } else edit = event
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
  const display =
    state.frame === before?.frame ? undefined : dashboard(state, job, adoption ?? input.base)
  // Keep the active curve with its generator, including across ordinary edits.
  // The host commits only its position and a single combined lamp deadline.
  const snapshot: Snapshot = state
  delete snapshot.playback
  if (state.intent.scene && due && position) {
    const { requests } = state.intent
    const index = requests.findIndex((d) => d.source === "scene")
    const demand = requests[index]!
    due.last.applied = demand
    requests[index] = { key: demand.key, source: "scene" }
    snapshot.playback = { ...position, through: due.last.at }
    snapshot.wake = deadline(Math.min(state.wake ?? Infinity, due.wake))
  }
  return { state: snapshot, commands, recallLevel, display, adoption }
}

const { parse, stringify } = JSON

function errorMessage(error: unknown): string {
  try {
    return String(error instanceof Error ? error.message : error).slice(0, 512)
  } catch {
    return "Unknown engine error"
  }
}

export function processBatch(input: string): string {
  const jobs: Job[] = parse(input)
  return stringify(
    jobs.map((job) => {
      let result
      try {
        result = run(job)
      } catch (error) {
        result = { error: errorMessage(error) }
      }
      return logs.length ? { ...result, logs: logs.splice(0) } : result
    }),
  )
}
