import { equal, sameCurve, schedule, type Color, type Definition } from "./index.ts"
export {
  black,
  curve,
  enter,
  from,
  fade,
  hold,
  mix,
  sequence,
  loop,
  repeat,
  hsb,
  hsl,
  kelvin,
  lerp,
  oklab,
  rgb,
  xy,
} from "./index.ts"

const definitions = new Map<string, Definition>()
export function animation(definition: Definition) {
  const { id, name, run } = definition
  if (
    typeof id !== "string" ||
    !id ||
    definitions.has(id) ||
    typeof name !== "string" ||
    !name ||
    !run
  )
    throw new TypeError("Expected unique animation id, name and run")
  definitions.set(id, definition)
}

let stream: ReturnType<typeof schedule>
const last: Color[] = []
let offset = 0,
  due = 0,
  done = false

// Buffer diagnostics separately from cues so a throw can still report earlier logs.
const records: [string, number, string][] = []
const maxLogs = 16
const maxLength = 512

function describe(value: unknown): string {
  try {
    if (typeof value === "object" && value !== null && !(value instanceof Error))
      return JSON.stringify(value) ?? String(value)
    return String(value)
  } catch {
    return "[unserializable]"
  }
}

function writer(level: string) {
  return (...args: unknown[]) => {
    // The generator runs at the previous frame's deadline, ahead of the lamps.
    const time = offset + due / 1e6
    if (records.length >= maxLogs) {
      if (records.length === maxLogs)
        records.push(["warn", time, "Further console messages suppressed for this window"])
      return
    }
    let message = ""
    for (const arg of args) {
      if (message) message += " "
      message += describe(arg).slice(0, maxLength)
      if (message.length >= maxLength) break
    }
    records.push([level, time, message.slice(0, maxLength)])
  }
}

const info = writer("info")
Object.defineProperty(globalThis, "console", {
  value: Object.freeze({
    debug: writer("debug"),
    log: info,
    info,
    warn: writer("warn"),
    error: writer("error"),
  }),
})

function logs() {
  return JSON.stringify(records.splice(0))
}

function start(id: string, count: number, elapsed = 0, members?: number[], seed?: number) {
  // QuickJS has no ambient entropy in the guest. Seed once per run so
  // changing the playback window never changes the random sequence.
  if (seed !== undefined) {
    let state = seed || 1
    Math.random = () => {
      state ^= state << 13
      state ^= state >>> 17
      state ^= state << 5
      return (state >>> 0) / 4294967296
    }
  }
  const def = definitions.get(id)
  if (!def) throw new RangeError("Unknown animation " + id)
  last.length = 0
  offset = elapsed
  due = 0
  done = false
  const run = elapsed && def.resume ? def.resume(elapsed) : def.run
  stream = schedule(run, members ?? Array(count).fill(1), elapsed)
}

function advance(horizon: number) {
  const batch = []
  let count = 0
  while (!done && due <= horizon) {
    const next = stream.next()
    if (next.done) {
      done = true
      break
    }
    const { at, until, curves } = next.value
    due = until
    let members: number[] = []
    for (let i = 0; i < curves.length; i++) {
      const { start, end, points } = curves[i]!
      // A neighbouring lamp's deadline never interrupts an ongoing fade.
      if (start !== at) continue
      const held = last[i]
      if (held && points.every((p) => equal(held, p))) continue
      if (++count > 512) throw new RangeError("Too many curves")
      if (!members.length || !sameCurve(curves[members[0]!]!, curves[i]!)) {
        members = []
        batch.push([at, members, points, end === Infinity ? 0 : (end - at) / 1e6])
      }
      members.push(i)
      last[i] = points.at(-1)!
    }
    if (until === Infinity) done = true
  }
  return JSON.stringify([batch, done])
}

Object.defineProperty(globalThis, "__lightflow", {
  value: Object.freeze({
    start,
    advance,
    logs,
    ids: () => JSON.stringify([...definitions.keys()]),
  }),
})
