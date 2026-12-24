// One guest per run. Only resume a generator at its next virtual deadline.
const definitions = new Map()
const consumed = new WeakSet()
let elapsed = 0,
  time = 0,
  deadline = 0,
  root,
  finished = false,
  commands = [],
  logs = []
let members,
  serial = 0,
  steps = 0

function number(value, min = -Infinity, max = Infinity) {
  if (!Number.isFinite(value) || value < min || value > max)
    throw new RangeError(`Expected a number in [${min}, ${max}]`)
  return value
}

const interpolate = (a, b, t) => a + (b - a) * t
export const remap = (v, a, b, c, d) => interpolate(c, d, (v - a) / (b - a))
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

export const fade = (target, seconds) => ({ type: "fade", target, seconds })
export const hold = (seconds) => ({ type: "hold", seconds })
export const light = (channels) => ({ type: "light", channels })
export const distribute = (make) => ({ type: "distribute", make })
export const mix = (a, b, weight) => ({ type: "mix", inputs: [a, b, weight] })
export { mix as lerp }

export const min = (...inputs) => ({ type: "min", inputs })
export const max = (...inputs) => ({ type: "max", inputs })
export const clamp = (value, low, high) => min(high, max(low, value))

// Shared by every branch in this guest, including nested factories.
export const now = () => elapsed + time / 1e6

export function repeat(item, count = Infinity) {
  if (count !== Infinity && (!Number.isSafeInteger(count) || count < 0))
    throw new RangeError("Expected a non-negative integer repeat count")
  return function* () {
    for (let i = 0; i < count; i++) {
      const start = time
      yield item
      if (count === Infinity && time === start)
        throw new RangeError("An infinite repeat must advance virtual time")
    }
  }
}

function end(seconds) {
  return time + Math.round(number(seconds, 0, 86400) * 1000000)
}

// Children yield absolute deadlines. A finished child keeps its last value but
// has no deadline, so it never blocks the parent or needs another wakeup.
function* parallel(children) {
  const running = children.map((iterator) => ({ iterator, at: time }))
  while (true) {
    let next = Infinity
    for (const child of running) {
      if (child.at === time) {
        const result = child.iterator.next()
        child.at = result.done ? Infinity : result.value
      }
      next = Math.min(next, child.at)
    }
    if (next === Infinity) return
    yield next
  }
}

function target(value, kind) {
  if (kind === "number") return { brightness: number(value) }
  if (kind === "color") return { color: color(value) }
  const result = {}
  if (value.brightness !== undefined)
    result.brightness = number(value.brightness, 0, 100)
  if (value.color !== undefined) result.color = color(value.color)
  if (!Object.keys(result).length) throw new TypeError("Empty light target")
  return result
}

function output(member) {
  return {
    member,
    emit(values, until) {
      if (commands.length >= 512) throw new RangeError("Too many fades")
      const { brightness, color } = values
      if (typeof brightness === "number") number(brightness, 0, 100)
      commands.push([
        time,
        member,
        brightness ?? null,
        color ?? null,
        (until - time) / 1e6,
      ])
    },
  }
}

// A settled channel can become the starting value of the next iteration.
// Send any unresolved value once, then refer to its per-lamp result by id.
function settled(type, args) {
  if (type === "mix") {
    const [a, b, weight] = args
    if (a === b || weight <= 0) return a
    if (weight >= 1) return b
    if (args.every(Number.isFinite)) return a * (1 - weight) + b * weight
  } else if (args.every(Number.isFinite)) return Math[type](...args)
  return ["saved", ++serial, [type, ...args]]
}

// Copy the outgoing paths before dropping their saved definitions. A saved
// value can occur more than once in the same expression.
function snapshot(path, sent) {
  if (!Array.isArray(path)) return path
  if (path[0] === "saved") {
    if (path.length === 2 || sent.has(path)) return ["saved", path[1]]
    sent.add(path)
  }
  return path.map((node) => snapshot(node, sent))
}

// A hold in a sibling branch doesn't end an active fade. Plan up to the
// earliest ramp endpoint. A changed input can interrupt the plan sooner.
function rampEnd(path) {
  if (!Array.isArray(path)) return Infinity
  if (path[0] === "fade") return path[2]
  let end = Infinity
  for (let i = 1; i < path.length; i++) end = Math.min(end, rampEnd(path[i]))
  return end
}

// Once all ramps on a channel end, their targets are already on the lamp.
function endpoint(_key, node) {
  return Array.isArray(node) && node[0] === "fade" && node[2] <= time
    ? node[4]
    : node
}

// A nested input keeps symbolic paths. Only the outermost operator emits cues.
// Absolute ramp times preserve the original trajectory across sibling deadlines.
function* combine(item, kind, out) {
  const { type, inputs } = item
  if (!inputs.length) throw new TypeError("Expected at least one input")
  const seed = ["start", ++serial]
  const source = out.paths
    ? { ...out.paths }
    : { brightness: seed, color: seed }
  const branches = inputs.map((_, i) => ({
    paths: type === "mix" && i === 2 ? { brightness: 0 } : { ...source },
  }))
  const children = inputs.map((input, i) =>
    walk(input, type === "mix" && i !== 2 ? kind : "number", branches[i]),
  )
  const previous = {}
  function update(until) {
    const values = {}
    for (const channel of ["brightness", "color"]) {
      if (
        (kind === "color" && channel === "brightness") ||
        (kind === "number" && channel === "color")
      )
        continue
      const args = branches.map(
        ({ paths }, i) =>
          paths[type === "mix" && i === 2 ? "brightness" : channel],
      )
      if (out.paths) {
        // Keep a settled value (including its per-lamp slot) across changes
        // to the other channel, even when that change finishes the child.
        const last = previous[channel]
        if (last && args.every((value, i) => value === last[i])) continue
        previous[channel] = args
      }
      if (
        type === "mix" &&
        args[0] === source[channel] &&
        args[1] === source[channel]
      ) {
        // An untouched channel stays omitted. After a flash, returning to
        // the source is itself a change that the lamp needs to receive.
        if (out.paths) out.paths[channel] = source[channel]
        else if (previous[channel] !== undefined)
          values[channel] = source[channel]
      } else if (out.paths) {
        const path = [type, ...args]
        out.paths[channel] =
          rampEnd(path) === Infinity ? settled(type, args) : path
      } else {
        values[channel] = [type, ...args]
      }
    }
    if (out.paths || !Object.keys(values).length) return
    // A color change must not replace an unchanged brightness track or
    // shorten its ramp. Combine channels only when their deadlines agree.
    const levelEnd = rampEnd(values.brightness)
    const colorEnd = rampEnd(values.color)
    const command = {}
    for (const [channel, path] of Object.entries(values)) {
      const last = previous[channel]
      previous[channel] = path
      const deadline = channel === "brightness" ? levelEnd : colorEnd
      if (
        last &&
        JSON.stringify(path) ===
          JSON.stringify(
            last,
            deadline === Infinity && rampEnd(last) === time ? endpoint : null,
          )
      )
        continue
      const sent = new Set()
      command[channel] = snapshot(path, sent)
      for (const saved of sent) saved.length = 2
    }
    if (!Object.keys(command).length) return
    if (
      levelEnd !== Infinity &&
      colorEnd !== Infinity &&
      levelEnd !== colorEnd
    ) {
      if (command.brightness !== undefined)
        out.emit({ brightness: command.brightness }, levelEnd)
      if (command.color !== undefined)
        out.emit({ color: command.color }, colorEnd)
    } else {
      const deadline = Math.min(levelEnd, colorEnd)
      out.emit(command, deadline === Infinity ? until : deadline)
    }
  }
  const start = time
  for (const until of parallel(children)) {
    update(until)
    yield until
  }
  // Propagate the settled expression to a containing operator. At the root
  // the previous ramp already reached this value unless a child just jumped.
  const jumped = branches.some((branch) => branch.jump === time)
  if (out.paths || time === start || jumped) update(time)
  if (jumped) out.jump = time
}

// Only consume iterators produced by a callback. A stored generator instance
// would share one cursor across repetitions and concurrent branches.
function* produced(result, kind, out) {
  if (typeof result?.next === "function") {
    if (consumed.has(result))
      throw new TypeError("Each factory call must return a fresh generator")
    consumed.add(result)
    for (const child of result) yield* walk(child, kind, out)
  } else yield* walk(result, kind, out)
}

function* walk(item, kind, out) {
  if (++steps > 4096) throw new RangeError("Too many instructions")
  if (typeof item === "function") return yield* produced(item(), kind, out)
  if (Array.isArray(item)) {
    for (const child of item) yield* walk(child, kind, out)
    return
  }
  if (typeof item?.next === "function")
    throw new TypeError(
      "Pass a generator function instead of a generator instance",
    )
  switch (item?.type) {
    case "hold": {
      const until = end(item.seconds)
      if (until > time) yield until
      return
    }
    case "light": {
      const { brightness, color } = item.channels
      const children = []
      if (brightness !== undefined)
        children.push(walk(brightness, "number", out))
      if (color !== undefined) children.push(walk(color, "color", out))
      if (!children.length) throw new TypeError("Empty light")
      yield* parallel(children)
      return
    }
    case "distribute":
      if (out.member !== -1)
        throw new TypeError("Distribute at the selection level")
      yield* parallel(
        Array.from({ length: members }, (_, index) =>
          produced(item.make(index), "light", output(index)),
        ),
      )
      return
    case "mix":
    case "min":
    case "max":
      yield* combine(item, kind, out)
      return
  }
  const fading = item?.type === "fade"
  const values = target(fading ? item.target : item, kind)
  const until = fading ? end(item.seconds) : time
  if (!out.paths) out.emit(values, until)
  else if (until > time) {
    for (const [channel, value] of Object.entries(values))
      out.paths[channel] = ["fade", time, until, out.paths[channel], value]
  } else out.jump = time
  if (until > time) yield until
  if (out.paths) Object.assign(out.paths, values)
}

function start(id, count, offset = 0) {
  const run = definitions.get(id)
  if (!run) throw new Error("Unknown animation " + id)
  members = count
  elapsed = offset
  const log = (...args) => {
    if (logs.length < 20) logs.push([now(), args.join(" ").slice(0, 512)])
  }
  root = produced(run({ members, now, log }), "light", output(-1))
}

function step(until) {
  if (finished || deadline > until) return false
  time = deadline
  const result = root.next()
  finished = result.done
  deadline = result.value
  return !finished && deadline <= until
}

function take() {
  const batch = JSON.stringify([commands, logs, finished])
  commands = []
  logs = []
  steps = 0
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
