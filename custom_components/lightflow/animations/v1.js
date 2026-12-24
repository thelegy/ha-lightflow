// Each VM evaluates this module once. The host drains promise jobs between ticks.
const definitions = new Map()
const pending = []
let time = 0,
  finished = false,
  failure,
  commands = [],
  logs = []

function number(value, min = -Infinity, max = Infinity) {
  if (!Number.isFinite(value) || value < min || value > max)
    throw new RangeError(`Expected a number in [${min}, ${max}]`)
  return value
}

export const clamp = (v, min, max) => Math.min(max, Math.max(min, v))
export const lerp = (a, b, t) => a + (b - a) * t
export const remap = (v, a, b, c, d) => lerp(c, d, (v - a) / (b - a))
export const wrap = (v, min, max) => {
  const size = max - min
  return min + ((((v - min) % size) + size) % size)
}

export function hs(hue, saturation = 100) {
  return Object.freeze({
    type: "hs",
    hue: wrap(number(hue), 0, 360),
    saturation: number(saturation, 0, 100),
  })
}

export function kelvin(temperature) {
  return Object.freeze({
    type: "kelvin",
    kelvin: Math.round(number(temperature, 1000, 10000)),
  })
}

export function xy(x, y) {
  if (y === 0 || x + y > 1) throw new RangeError("Expected y > 0 and x + y ≤ 1")
  return Object.freeze({
    type: "xy",
    x: number(x, 0, 1),
    y: number(y, 0, 1),
  })
}

export function rgb(r, g, b) {
  for (const v of [r, g, b]) number(v, 0, 255)
  const max = Math.max(r, g, b),
    delta = max - Math.min(r, g, b)
  if (!max) throw new RangeError("Use brightness 0 for black")
  if (!delta) return hs(0, 0)
  const h =
    max === r
      ? (g - b) / delta
      : max === g
        ? 2 + (b - r) / delta
        : 4 + (r - g) / delta
  return hs(60 * h, (100 * delta) / max)
}

function color(value) {
  switch (value.type) {
    case "hs":
      return hs(value.hue, value.saturation)
    case "kelvin":
      return kelvin(value.kelvin)
    case "xy":
      return xy(value.x, value.y)
    default:
      throw new TypeError("Invalid color")
  }
}

export function animation(definition) {
  const { id, name, run } = definition
  if (
    typeof id !== "string" ||
    !id ||
    definitions.has(id) ||
    typeof name !== "string" ||
    !name ||
    typeof run !== "function"
  )
    throw new TypeError("Expected unique animation id, name and run function")
  definitions.set(id, run)
}

function wait(seconds) {
  const at = time + Math.round(number(seconds, 0, 86400) * 1000000)
  if (pending.length >= 512) throw new RangeError("Too many pending waits")
  return new Promise((resolve) => pending.push({ at, resolve }))
}

function fade(index) {
  return ({ brightness, color: tint }, duration = 0) => {
    if (brightness === undefined && tint === undefined)
      throw new TypeError("Empty fade")
    if (commands.length >= 512) throw new RangeError("Too many fades")
    const level = brightness === undefined ? null : number(brightness, 0, 100)
    const target = tint === undefined ? null : color(tint)
    commands.push([time, index, level, target, number(duration, 0, 86400)])
    return wait(duration)
  }
}

function start(id, count, elapsed = 0) {
  const run = definitions.get(id)
  if (!run) throw new Error("Unknown animation " + id)
  const members = Array.from({ length: count }, (_, i) =>
    Object.freeze({ fade: fade(i) }),
  )
  const light = Object.freeze({
    fade: fade(-1),
    members: Object.freeze(members),
  })
  const now = () => elapsed + time / 1000000
  const log = (...args) => {
    if (logs.length < 20) logs.push([now(), args.join(" ").slice(0, 512)])
  }
  Promise.resolve(run({ light, wait, now, log })).then(
    () => {
      finished = true
    },
    (error) => {
      failure = String(error) || "Animation failed"
    },
  )
}

function step(until) {
  if (failure) throw new Error(failure)
  if (finished) return false
  if (!pending.length)
    throw new Error("Animation stalled without a scheduled wait")
  // JS sort is stable, including waits with the same deadline.
  pending.sort((a, b) => a.at - b.at)
  if (pending[0].at > until) return false
  const event = pending.shift()
  time = event.at
  event.resolve()
  return true
}

function take() {
  const batch = JSON.stringify([commands, logs, finished])
  commands = []
  logs = []
  return batch
}

Object.defineProperty(globalThis, "__lightflow", {
  value: Object.freeze({
    start,
    step,
    take,
    ids: () => JSON.stringify([...definitions.keys()]),
  }),
})
