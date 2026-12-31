import { MAX_DEGREE, type Points } from "./animation/bernstein.ts"
import type { Color as AnimationColor } from "./animation/color.ts"
import { colorAt, crossfade, currentColor, type Entry } from "./animation/scene.ts"
import type { Color } from "./color.ts"
import { type Mapping } from "./layout.ts"
import {
  destination,
  fade,
  preview,
  resolve,
  winners,
  type Demand,
  type Frame,
  type Source,
} from "./timing.ts"

export interface Cue {
  readonly points: Points<AnimationColor>
  readonly at: number
  readonly duration: number
}

type Batch = {
  readonly cues: readonly Cue[]
}

type Mask = { key: string; sources: readonly Source[] }
export type Target = { level?: number; color?: Color }
type Channel = keyof Target
type Scene = {
  key: string
  effect: string
  lastLevel?: number
  mapping?: Mapping
  entry?: Entry
}

export type Edit =
  | {
      type: "manual"
      /** Complete steady destination supplied by the host. */
      level?: number
      color?: Color
      changed?: readonly Channel[]
      transition?: number
      stopScene?: boolean
      resumeScene?: boolean
      switchAt?: number | null
    }
  | {
      type: "request"
      key: string
      source?: "motion" | "manual" | "blackout"
      level?: number
      color?: number
      ttl?: number
    }
  | { type: "inhibit"; key: string; sources: readonly ("motion" | "notification" | "scene")[] }
  | { type: "release"; key: string }
  | { type: "pulse"; key: string; wake?: boolean }
  | ({
      type: "scene"
      key?: string
      effect: string
      /** Follow the lamp brightness, falling back to this value when off. */
      lastLevel?: number
      manual?: Target
      transition?: number
      keepManual?: boolean
      resume?: boolean
      mapping?: Mapping
    } & Batch)
  | ({ type: "cues"; key: string } & Batch)

export interface Intent {
  requests: Demand[]
  inhibitors: Mask[]
  scene: Scene | null
  /** Manual channels that take priority over a pending or playing scene. */
  overrides: readonly Channel[]
}

export function emptyIntent(): Intent {
  return { requests: [], inhibitors: [], scene: null, overrides: [] }
}

function find(intent: Intent, key: string) {
  return intent.requests.find((d) => d.key === key)
}

function manualTarget(intent: Intent) {
  const level = find(intent, "manual")?.level
  return level === undefined ? undefined : destination(level)
}

export function adoptBase(intent: Intent, level: number, color?: Color) {
  const base: Demand = { key: "base", source: "base", level, color }
  const index = intent.requests.findIndex((d) => d.key === "base")
  if (index >= 0) intent.requests[index] = base
  else intent.requests.push(base)
}

export function rememberColor(intent: Intent, color: Color) {
  const base = find(intent, "base")
  if (base && base.color === undefined) {
    intent.requests[intent.requests.indexOf(base)] = { ...base, color }
  }
}

export function active(intent: Intent, now: number): Demand[] {
  const masked = new Set(intent.inhibitors.flatMap((mask) => mask.sources))
  const demands = intent.requests.filter(
    (d) => now < (d.until ?? Infinity) && !masked.has(d.source),
  )
  if (intent.scene) {
    const { lastLevel, entry } = intent.scene
    const index = demands.findIndex((d) => d.key === "manual" && d.until === undefined)
    const manual = demands[index]
    const sceneIndex = demands.findIndex((d) => d.source === "scene")
    const scene = demands[sceneIndex]
    if (scene?.curve) {
      let curve = scene.curve
      if (lastLevel !== undefined) {
        // The slider sets the destination even during a fade. When starting
        // from off, use the remembered level without turning the base on.
        const level = destination(manual?.level ?? find(intent, "base")?.level ?? 0) || lastLevel
        curve = { ...curve, level }
      }
      if (entry && now < entry.end) curve = crossfade(curve, entry, now)
      demands[sceneIndex] = { ...scene, curve }
    }
    if (manual) {
      const { overrides } = intent
      // Only a channel edited during playback can compete with the scene.
      // Keep that override in the original slot for ties with other requests.
      const { level, steadyLevel, switchAt, color, colorEnd } = manual
      demands[index] = {
        key: "manual",
        source: "manual",
        ...(overrides.includes("level") && { level, steadyLevel, switchAt }),
        ...(overrides.includes("color") && { color, colorEnd }),
      }
      demands.push({ ...manual, source: "base" })
    }
  }
  return demands
}

export function steady(demands: Demand[]): Demand[] {
  return demands
    .filter((d) => d.source !== "scene" && d.source !== "notification")
    .map((d) => (d.steadyLevel === undefined ? d : { ...d, level: d.steadyLevel }))
}

/** Sample without advancing the clock, expiring leases or changing command history. */
export function estimate(intent: Intent, at: number, mode: "active" | "steady" = "active"): Frame {
  const demands = active(intent, at)
  return preview(winners(mode === "steady" ? steady(demands) : demands, at), at)
}

function release(intent: Intent, key: string) {
  const request = find(intent, key)
  const mask = intent.inhibitors.find((m) => m.key === key)
  intent.requests = intent.requests.filter((d) => d.key !== key)
  intent.inhibitors = intent.inhibitors.filter((m) => m.key !== key)
  if (key === intent.scene?.key) intent.scene = null
  if (key === "manual") intent.overrides = []
  // Changing only the overlay leaves the regular plan on its existing clock.
  return (request && !request.pulse) || mask?.sources.some((s) => s !== "notification")
    ? "edit"
    : "tick"
}

function resolvedLevel(demands: Demand[], now: number) {
  return resolve(winners(demands, now), now).level
}

function manual(
  intent: Intent,
  now: number,
  edit: Extract<Edit, { type: "manual" }>,
  duration: number,
) {
  const demands = active(intent, now)
  if (edit.stopScene && intent.scene) release(intent, intent.scene.key)
  const { level, color } = edit
  if (level === undefined && color === undefined) return
  const changed = edit.changed ?? (["level", "color"] as const).filter((k) => edit[k] !== undefined)
  const previous = find(intent, "manual")
  const overrides = intent.overrides
  release(intent, "manual")
  if (!edit.resumeScene) intent.overrides = [...new Set([...overrides, ...changed])]
  if (intent.scene?.lastLevel !== undefined && level && changed.includes("level")) {
    // Scale the scene with the new steady target instead of masking its curve.
    intent.overrides = intent.overrides.filter((channel) => channel !== "level")
  }
  if (level === 0 && changed.includes("level"))
    intent.requests = intent.requests.filter((d) => d.source !== "notification")

  // A color edit retimes the existing manual fade, never a pulse or other overlay.
  const levels = previous && !changed.includes("level") ? [previous] : demands
  const start = resolvedLevel(levels, now)
  const base = resolvedLevel(steady(levels), now)
  // The scene already transitions to the scaled output. On release the
  // bulb needs the destination, while fixed members still need their ramp.
  const sceneLevel = intent.scene && !intent.overrides.includes("level")
  const fadeColor = changed.includes("color") || now < (previous?.colorEnd ?? now)
  intent.requests.push({
    key: "manual",
    source: "manual",
    level: level === undefined || sceneLevel ? level : fade(now, start, level, duration),
    steadyLevel:
      level !== undefined && duration && (sceneLevel || base !== start)
        ? fade(now, base, level, duration)
        : undefined,
    switchAt: edit.switchAt ?? undefined,
    color,
    colorEnd: color !== undefined && fadeColor && duration ? now + duration : undefined,
  })
}

function startScene(intent: Intent, scene: Scene, keepManual: boolean) {
  // Timed manual leases belong to automation, not the steady input.
  if (!keepManual && find(intent, "manual")?.until !== undefined) release(intent, "manual")
  if (intent.scene && intent.scene.key !== scene.key) release(intent, intent.scene.key)
  release(intent, scene.key)
  intent.scene = scene
  intent.requests.push({ key: scene.key, source: "scene" })
}

// Fold all due cues before resolving a single command, even after a late wake.
function applyCues(intent: Intent, now: number, batch: Batch) {
  const scene = intent.scene!
  const index = intent.requests.findIndex((d) => d.key === scene.key)
  let previous = -Infinity
  for (const { at, duration, points } of batch.cues) {
    if (!Number.isFinite(at) || at < previous || at > now)
      throw new RangeError("Expected ordered, due cues")
    if (
      !Number.isFinite(duration) ||
      duration < 0 ||
      !points?.length ||
      points.length > MAX_DEGREE + 1 ||
      (duration === 0 && points.length !== 1) ||
      points.some((c) => ![c.L, c.a, c.b].every(Number.isFinite))
    )
      throw new RangeError("Invalid animation curve")
    previous = at
    const request = intent.requests[index]!
    const old = request.curve && colorAt(request.curve, at)
    const first = points[0]
    const continuous = old && Math.hypot(first.L - old.L, first.a - old.a, first.b - old.b) < 1e-7
    intent.requests[index] = {
      key: scene.key,
      source: "scene",
      curve: { start: at, duration, points, mapping: scene.mapping, continuous },
    }
  }
}

export type Change =
  | { type: "refresh" | "tick" | "join" }
  | { type: "edit"; transition?: number }
  | Extract<Edit, { type: "cues" | "scene" }>

// Mutate only the per-step draft. All previous requests and tracks are immutable.
export function apply(intent: Intent, now: number, edit: Edit, defaultTransition: number): Change {
  if (edit.type === "manual") {
    if (edit.switchAt != null) {
      if (!Number.isFinite(edit.switchAt)) throw new RangeError("Invalid switch deadline")
      manual(intent, now, edit, 0)
      return { type: "edit" }
    }
    const stopOnly = edit.stopScene && edit.level === undefined && edit.color === undefined
    const transition = edit.transition ?? (stopOnly ? 0 : defaultTransition)
    if (!Number.isFinite(transition) || transition < 0) throw new RangeError("Invalid transition")
    manual(intent, now, edit, transition)
    return { type: "edit", transition }
  }
  const key = edit.key ?? "scene"
  if (!key.trim()) throw new RangeError("Expected a request key")
  if (key === "base") throw new RangeError("Reserved base key")
  if (edit.type === "release") return { type: release(intent, key) }
  if (key === "manual" && !(edit.type === "request" && edit.source === "manual")) {
    throw new RangeError("Reserved manual key")
  }
  if (edit.type === "scene" || edit.type === "cues") {
    if (edit.type === "scene") {
      const duration = edit.resume ? 0 : (edit.transition ?? defaultTransition)
      if (!Number.isFinite(duration) || duration < 0) throw new RangeError("Invalid transition")
      const scene: Scene = {
        key,
        effect: edit.effect,
        lastLevel: edit.lastLevel,
        mapping: edit.mapping,
      }
      if (duration) {
        const from = currentColor(resolve(winners(active(intent, now), now), now), edit.mapping)
        scene.entry = { start: now, end: now + duration, from }
      }
      if (edit.manual) {
        manual(intent, now, { type: "manual", ...edit.manual, changed: ["level"] }, 0)
      }
      // Restore already has the exact channels, including edits committed
      // while the host was registering wrappers or loading the first cues.
      const keep = edit.keepManual || (edit.key !== undefined && manualTarget(intent) === 0)
      startScene(intent, scene, edit.resume || keep)
      if (!edit.resume) intent.overrides = keep ? ["level", "color"] : []
      // A slider edit made while the first cues were loading also scales playback.
      if (scene.lastLevel !== undefined && manualTarget(intent)) {
        intent.overrides = intent.overrides.filter((channel) => channel !== "level")
      }
    }
    applyCues(intent, now, edit)
    return edit
  }
  if (key === "scene") throw new RangeError("Reserved scene key")
  if (edit.type === "request") {
    const source = edit.source ?? "motion"
    if (source !== "blackout" && edit.level === undefined && edit.color === undefined) {
      throw new RangeError("Expected brightness or color")
    }
    const ttl = edit.ttl ?? (source === "motion" ? 90 : undefined)
    if (ttl !== undefined && (!Number.isFinite(ttl) || ttl <= 0))
      throw new RangeError("Invalid lease duration")
    const demand: Demand = {
      key,
      source,
      level: source === "blackout" ? 0 : edit.level,
      color: edit.color,
      until: ttl === undefined ? undefined : now + ttl,
    }
    const existing = intent.requests.findIndex((d) => d.key === key && d.source === source)
    if (existing < 0) {
      release(intent, key)
      intent.requests.push(demand)
    } else {
      intent.requests[existing] = demand
    }
    if (key === "manual") intent.overrides = ["level", "color"]
  } else if (edit.type === "inhibit") {
    const change = release(intent, key)
    intent.inhibitors.push({ key, sources: edit.sources.filter((s: Source) => s !== "blackout") })
    return { type: edit.sources.every((s) => s === "notification") ? change : "edit" }
  } else if (edit.type === "pulse") {
    const current = estimate(intent, now).level
    const manualOff =
      manualTarget(intent) === 0 && (!intent.scene || intent.overrides.includes("level"))
    if (edit.wake || (current && !manualOff)) {
      const change = release(intent, key)
      const points = [
        [0, 0],
        [0.4, 1],
        [0.8, 0.25],
        [1.2, 1],
        [1.6, 0.25],
        [2, 0],
      ] as const
      intent.requests.push({
        key,
        source: "notification",
        pulse: { start: now, points },
        until: now + points.at(-1)![0],
      })
      return { type: change }
    }
    return { type: "tick" }
  } else {
    throw new RangeError("Unknown lamp edit")
  }
  return { type: "edit" }
}
