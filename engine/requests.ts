import { MAX_DEGREE, type Points } from "./animation/bernstein.ts"
import type { Color as AnimationColor } from "./animation/color.ts"
import { manualTint } from "./animation/render.ts"
import { colorAt, crossfade, currentColor, tintColor, type Entry } from "./animation/scene.ts"
import type { Color } from "./color.ts"
import { type Mapping } from "./layout.ts"
import {
  destination,
  fade,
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
type Scene = { key: string; effect: string; mapping?: Mapping; entry?: Entry }

export type Edit =
  | {
      type: "manual"
      level?: number
      color?: Color
      transition?: number
      stopScene?: boolean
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
  held?: Demand
  lastLevel: number
}

export function emptyIntent(): Intent {
  return { requests: [], inhibitors: [], scene: null, lastLevel: 1 }
}

function find(intent: Intent, key: string) {
  return intent.requests.find((d) => d.key === key)
}

export function manualTarget(intent: Intent) {
  const level = find(intent, "manual")?.level
  return level === undefined ? undefined : destination(level)
}

export function adoptBase(intent: Intent, level: number, color?: Color) {
  const base: Demand = { key: "base", source: "base", level, color }
  const index = intent.requests.findIndex((d) => d.key === "base")
  if (index >= 0) intent.requests[index] = base
  else intent.requests.push(base)
  if (level) intent.lastLevel = level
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
  const entry = intent.scene?.entry
  if (entry && now < entry.end) {
    const index = demands.findIndex((d) => d.source === "scene")
    const scene = demands[index]
    if (scene?.curve) demands[index] = { ...scene, curve: crossfade(scene.curve, entry, now) }
  }
  if (intent.scene && intent.held) demands.push(intent.held)
  return demands
}

export function steady(intent: Intent, demands: Demand[]): Demand[] {
  const result = demands
    .filter((d) => d.source !== "scene" && d.source !== "notification")
    .map((d) => (d.steadyLevel === undefined ? d : { ...d, level: d.steadyLevel }))
  if (!intent.scene && intent.held) result.push(intent.held)
  return result
}

/** Sample without advancing the clock, expiring leases or changing command history. */
export function estimate(intent: Intent, at: number, mode: "active" | "steady" = "active"): Frame {
  const demands = active(intent, at)
  return resolve(winners(mode === "steady" ? steady(intent, demands) : demands, at), at)
}

function release(intent: Intent, key: string) {
  intent.requests = intent.requests.filter((d) => d.key !== key)
  intent.inhibitors = intent.inhibitors.filter((m) => m.key !== key)
  if (key === intent.scene?.key) {
    intent.scene = null
    delete intent.held
  }
}

function resolvedLevel(demands: Demand[], now: number) {
  return resolve(winners(demands, now), now).level
}

// Never freeze a temporary pulse into a new underlying scene or manual target.
function underlying(demands: Demand[], now: number) {
  const base = demands.filter((d) => d.source !== "notification")
  const owners = winners(base, now)
  const frame = resolve(owners, now)
  const tint = owners.color?.colorFade
  if (!tint || now >= tint.start + tint.duration) return frame
  // Retarget a manual white or chromatic fade in its own mode. A mixed
  // transition can still contain colors its destination cannot represent.
  if (typeof tint.manualFrom === typeof frame.color)
    return { ...frame, color: manualTint(tint, now, frame.color) }
  return { ...frame, sceneColor: colorAt(tint, now) }
}

function manual(
  intent: Intent,
  now: number,
  edit: Extract<Edit, { type: "manual" }>,
  duration: number,
) {
  const demands = active(intent, now)
  const frame = underlying(demands, now)
  const current = frame.level
  const previous = find(intent, "manual")
  let level = edit.level
  if (edit.stopScene && intent.scene) {
    release(intent, intent.scene.key)
    level ??= current
  }
  if (level === undefined && edit.color === undefined && intent.scene) {
    release(intent, "manual")
    return
  }
  if (
    level === undefined &&
    (edit.color === undefined || (manualTarget(intent) ?? current) === 0)
  ) {
    level = intent.lastLevel
  }
  if (level === 0) {
    intent.requests = intent.requests.filter((d) => d.source !== "notification")
  } else if (level !== undefined) {
    intent.lastLevel = level
  }

  // Color and brightness share the native transition duration. Retime an
  // in-flight manual fade from its current value to the original destination.
  let target = previous?.level
  let fixed = previous?.steadyLevel
  if (level === undefined && typeof target === "object") level = destination(target)
  if (level !== undefined) {
    const start = resolvedLevel(demands, now)
    const base = resolvedLevel(steady(intent, demands), now)
    target = fade(now, start, level, duration)
    fixed = duration && base !== start ? fade(now, base, level, duration) : undefined
  }
  // Scene subdivisions must not shorten a color-only transition. Store
  // unit-intensity endpoints so brightness continues to come from the scene.
  let colorFade: Demand["colorFade"]
  if (intent.scene && target === undefined && edit.color !== undefined && duration) {
    const from = currentColor({ ...frame, level: 1 })
    const to = tintColor(edit.color)
    const manualFrom = frame.sceneColor ? undefined : frame.color
    colorFade = { start: now, duration, points: [from, to], manualFrom }
  }
  release(intent, "manual")
  intent.requests.push({
    key: "manual",
    source: "manual",
    level: target,
    steadyLevel: fixed,
    switchAt: edit.switchAt ?? undefined,
    color: edit.color ?? previous?.color,
    colorFade,
  })
}

function startScene(intent: Intent, scene: Scene, keepManual: boolean) {
  let held = intent.held
  const previous = find(intent, "manual")
  if (!keepManual && previous) {
    if (previous.until === undefined) {
      held = {
        key: "scene",
        source: "base",
        level: previous.steadyLevel ?? previous.level ?? held?.level,
        color: previous.color ?? held?.color,
      }
    }
    release(intent, "manual")
  }
  if (intent.scene && intent.scene.key !== scene.key) release(intent, intent.scene.key)
  release(intent, scene.key)
  intent.scene = scene
  intent.held = held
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
    const freeze = edit.stopScene && edit.level === undefined && edit.color === undefined
    const transition = edit.transition ?? (freeze ? 0 : defaultTransition)
    if (!Number.isFinite(transition) || transition < 0) throw new RangeError("Invalid transition")
    manual(intent, now, edit, transition)
    return { type: "edit", transition }
  }
  const key = edit.key ?? "scene"
  if (!key.trim()) throw new RangeError("Expected a request key")
  if (key === "base") throw new RangeError("Reserved base key")
  if (edit.type === "release") {
    release(intent, key)
    return { type: "edit" }
  }
  if (key === "manual" && !(edit.type === "request" && edit.source === "manual")) {
    throw new RangeError("Reserved manual key")
  }
  if (edit.type === "scene" || edit.type === "cues") {
    if (edit.type === "scene") {
      const keep =
        edit.resume || edit.keepManual || (edit.key !== undefined && manualTarget(intent) === 0)
      const duration = edit.resume ? 0 : (edit.transition ?? defaultTransition)
      if (!Number.isFinite(duration) || duration < 0) throw new RangeError("Invalid transition")
      const scene: Scene = { key, effect: edit.effect, mapping: edit.mapping }
      if (duration) {
        const from = currentColor(underlying(active(intent, now), now))
        scene.entry = { start: now, end: now + duration, from }
      }
      startScene(intent, scene, keep)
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
  } else if (edit.type === "inhibit") {
    release(intent, key)
    intent.inhibitors.push({ key, sources: edit.sources.filter((s: Source) => s !== "blackout") })
  } else if (edit.type === "pulse") {
    const current = estimate(intent, now).level
    if (edit.wake || (current && manualTarget(intent) !== 0)) {
      release(intent, key)
      const points = [
        [0, current],
        [0.4, 1],
        [0.8, 0.25],
        [1.2, 1],
        [1.6, 0.25],
        [2, current],
      ] as const
      intent.requests.push({
        key,
        source: "notification",
        level: { start: now, points },
        color: 2700,
        until: now + points.at(-1)![0],
      })
    }
    return { type: "join" }
  } else {
    throw new RangeError("Unknown lamp edit")
  }
  return { type: "edit" }
}

type SavedTarget = { level?: number | null; color?: Color | null }
export interface Preferences {
  last_level?: number
  base?: SavedTarget
  manual?: SavedTarget
  steady?: SavedTarget
  blackouts?: string[]
}

/** The host owns playback and decides which scenes can resume after a restart. */
export function preferences(intent: Intent): Preferences {
  function durable(d?: Demand): SavedTarget | undefined {
    if (!d || d.until !== undefined) return
    return {
      level: d.level === undefined ? null : destination(d.level),
      color: d.color ?? null,
    }
  }
  return {
    last_level: intent.lastLevel,
    base: durable(find(intent, "base")),
    manual: durable(find(intent, "manual")),
    steady: durable(intent.held),
    blackouts: intent.requests
      .filter((d) => d.source === "blackout" && d.until === undefined)
      .map((d) => d.key),
  }
}

export function restore(saved: Preferences, adaptive: boolean): Intent {
  const intent = emptyIntent()
  intent.lastLevel = saved.last_level ?? 1
  function demand(key: string, value: SavedTarget): Demand {
    return {
      key,
      source: key === "manual" ? "manual" : "base",
      level: value.level ?? undefined,
      color: key === "base" && adaptive ? undefined : (value.color ?? undefined),
    }
  }
  if (saved.base) intent.requests.push(demand("base", saved.base))
  if (saved.manual) intent.requests.push(demand("manual", saved.manual))
  if (saved.steady) intent.held = demand("scene", saved.steady)
  for (const key of saved.blackouts ?? [])
    intent.requests.push({ key, source: "blackout", level: 0 })
  return intent
}
