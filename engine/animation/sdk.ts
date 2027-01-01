import { transform } from "sucrase"
import * as sdk from "./index.ts"
import type { Definition } from "./index.ts"

export const logs: [label: string, level: string, at: number, message: string][] = []

function describe(value: unknown): string {
  try {
    if (typeof value === "object" && value !== null && !(value instanceof Error))
      return JSON.stringify(value) ?? String(value)
    return String(value)
  } catch {
    return "[unserializable]"
  }
}

// Each evaluation gets its own registrations, virtual console and random stream.
export function collection(source: string, label: string, seed = 1) {
  const definitions = new Map<string, Definition>()
  const clock = { time: 0 }
  function writer(level: string) {
    return (...args: unknown[]) => {
      if (logs.length >= 16) {
        if (logs.length === 16)
          logs.push([
            label,
            "warn",
            clock.time,
            "Further console messages suppressed for this window",
          ])
        return
      }
      let message = ""
      for (const arg of args) {
        if (message) message += " "
        message += describe(arg).slice(0, 512)
        if (message.length >= 512) break
      }
      logs.push([label, level, clock.time, message.slice(0, 512)])
    }
  }
  const info = writer("info")
  const console = {
    debug: writer("debug"),
    log: info,
    info,
    warn: writer("warn"),
    error: writer("error"),
  }
  const math = Object.create(Math)
  math.random = () => {
    seed ^= seed << 13
    seed ^= seed >>> 17
    seed ^= seed << 5
    return (seed >>> 0) / 4294967296
  }

  function animation(definition: Definition) {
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

  const { code } = transform(source, {
    transforms: ["typescript", "imports"],
    disableESTransforms: true,
    keepUnusedImports: true,
  })
  const { schedule: _schedule, play: _play, equal: _equal, ...api } = sdk
  const load = (name: string) => {
    if (name !== "lightflow/v1") throw new Error("Only lightflow/v1 is available")
    return { ...api, animation }
  }
  // The entire bundle runs inside QuickJS with no host module loader.
  new Function("require", "exports", "console", "Math", code)(load, {}, console, math)
  return { definitions, clock }
}
