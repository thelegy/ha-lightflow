import type { Cue } from "../requests.ts"
import type { Demand } from "../timing.ts"
import { equal, schedule } from "./index.ts"
import { COMMAND_GAP } from "./render.ts"
import { collection } from "./sdk.ts"

export interface Start {
  type: "start"
  run: string
  source: string
  label: string
  animation: string
  counts: number[]
  elapsed: number
  speed: number
  seed: number
}

export interface Position {
  run: string
  index: number
  start: number
  through?: number
}

const WINDOW = 5
type Scheduled = Cue & { dispatch: number; applied?: Demand }

// One generator for the entire ordered selection. All times in the queues
// are relative to the instant the host accepts the prepared animation.
export class Playback {
  private readonly queues: (Scheduled[] | null)[]
  private readonly speed: number
  private readonly elapsed: number
  private readonly clock
  private stream?: ReturnType<typeof schedule>
  private due = 0
  private dispatchUs = -Infinity
  private refill = Infinity

  constructor({ source, label, animation, seed, counts, elapsed, speed }: Start) {
    const { definitions, clock } = collection(source, label, seed || 1)
    const def = definitions.get(animation)
    if (!def) throw new RangeError("Unknown animation " + animation)
    this.clock = clock
    this.speed = speed
    this.elapsed = elapsed
    this.queues = counts.map(() => [])
    this.stream = schedule(
      elapsed && def.resume ? def.resume(elapsed) : def.run,
      counts,
      elapsed,
    )
    this.fill(2 * WINDOW)
  }

  get running() {
    return this.stream !== undefined
  }

  detach(index: number) {
    this.queues[index] = null
    return !this.queues.some(Boolean)
  }

  private fill(untilSeconds: number) {
    const horizon = Math.round(untilSeconds * this.speed * 1e6)
    let count = 0
    while (this.stream && this.due <= horizon) {
      this.clock.time = this.elapsed + this.due / 1e6
      const next = this.stream.next()
      if (next.done) {
        this.stream = undefined
        break
      }
      const { at, until, curves } = next.value
      this.due = until
      if (until === Infinity) this.stream = undefined
      for (const [i, { start, end, points }] of curves.entries()) {
        const queue = this.queues[i]
        if (!queue || start !== at) continue
        const held = queue.at(-1)?.points.at(-1)
        if (held && points.every((p) => equal(held, p))) continue
        if (++count > 512) throw new RangeError("Too many curves")
        // Accumulate the command gap in microseconds so a cue exactly on
        // the next deadline never slips into the following interval.
        const timeUs = Math.round(at / this.speed)
        if (timeUs > this.dispatchUs)
          this.dispatchUs = Math.max(timeUs, this.dispatchUs + COMMAND_GAP * 1e6)
        const duration = end === Infinity ? 0 : (end - at) / 1e6 / this.speed
        queue.push({ at: timeUs / 1e6, points, duration, dispatch: this.dispatchUs / 1e6 })
      }
    }
    // Skip empty windows. A long hold needs no host calls until its next
    // generator deadline enters the ten-second lookahead.
    const windows = Math.ceil(this.due / (this.speed * WINDOW * 1e6))
    this.refill = this.stream ? (windows - 2) * WINDOW : Infinity
  }

  // Only an incoming snapshot acknowledges a cue. Solar forecasts, cancelled
  // calls and latency retries can read the same window without resuming JS twice.
  current({ index, through }: Position) {
    const queue = this.queues[index]!
    if (through === undefined) throw new RangeError("Missing playback position")
    // At high speeds several cues can share a microsecond. Keep the last.
    while (queue[1] && queue[1].at <= through) queue.shift()
    return queue[0]?.applied
  }

  read({ index, start, through }: Position, now: number) {
    while (start + this.refill <= now) this.fill(this.refill + 2 * WINDOW)
    const queue = this.queues[index]!
    let i = through === undefined ? 0 : 1
    const cues: Cue[] = []
    while (queue[i] && start + queue[i]!.dispatch <= now) {
      const { at, duration, points } = queue[i++]!
      cues.push({ at: start + at, duration, points })
    }
    const wake = start + Math.min(this.refill, queue[i]?.dispatch ?? Infinity)
    const last = queue[i - 1]!
    return { cues, wake, last }
  }
}
