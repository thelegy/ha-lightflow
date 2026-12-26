import { sameColor, type Color } from "./color.ts"
import { adopt, binary, boundaries, brightness, ramp } from "./layout.ts"
import { deadline, round } from "./math.ts"
import {
  adjustments,
  memberColor,
  type Adjustments,
  type Command,
  type Lamp,
  type Member,
} from "./output.ts"
import {
  active,
  adoptBase,
  apply,
  emptyIntent,
  manualTarget,
  rememberColor,
  restore,
  steady,
  type Cue,
  type Edit,
  type Intent,
  type Preferences,
  type Refresh,
} from "./requests.ts"
import { destination, resolve, segment, winners, type Frame } from "./timing.ts"

export type Event =
  | Edit
  | { type: "refresh" | "tick" | "sun" | "curves" }
  | { type: "observe"; id: string; reason: "report" | "direct" | "availability" }
  | { type: "failed"; ids: readonly string[] }
  | { type: "restore"; preferences: Preferences; cues: readonly Cue[]; defer?: boolean }

type Sent = Omit<Command, "duration"> & { readonly end: number }
type SteadyTarget = { level: number; base: Color | null; adjusted: Color | null }

export interface State {
  managed: boolean
  adopted: boolean
  yielded: readonly string[]
  nativeWake: number | null
  independentDimming?: boolean
  followingSun: boolean
  steadyTarget?: SteadyTarget
  intent: Intent
  frame: Frame
  /** Dashboard destination during a manual transition, otherwise the sampled level. */
  brightness: number
  sunAvailable: boolean
  sent: readonly Sent[]
  wake: number | null
}

export interface Plan {
  readonly state: State
  readonly commands: readonly Command[]
}

const available = (m: Member) => m.available !== false
const native = (m: Member) => m.kind === "fade"

function observeBase(intent: Intent, members: readonly Member[], adaptive: boolean) {
  const levels = []
  let anyOn = false
  let color: Color | undefined
  for (const member of members) {
    if (!available(member)) continue
    anyOn ||= member.on
    if (member.kind === "binary") continue
    levels.push({
      curve: ramp(member.mapping),
      brightness: member.on ? member.brightness || 255 : 0,
    })
    if (member.on && !adaptive) color ??= member.color
  }
  const level = levels.some((m) => m.brightness) ? adopt(levels) : Number(anyOn)
  adoptBase(intent, level, color)
}

function initial(lamp: Lamp, now: number, shift: Adjustments, saved?: Preferences): State {
  const intent = saved ? restore(saved, shift.adaptive) : emptyIntent()
  if (!saved) observeBase(intent, lamp.members, shift.adaptive)
  const frame = resolve(winners(intent.requests, now), now)
  return {
    intent,
    frame,
    managed: !!saved,
    adopted: !saved,
    yielded: [],
    nativeWake: null,
    wake: null,
    sent: [],
    followingSun: false,
    sunAvailable: shift.sunAvailable,
    brightness: publish(intent, frame),
  }
}

function publish(intent: Intent, frame: Frame) {
  const level = frame.owner === "manual" ? (manualTarget(intent) ?? frame.level) : frame.level
  return level ? Math.max(1, round(255 * level)) : 0
}

type Send = (
  member: Member,
  value: number,
  color: Color | null,
  duration?: number,
  retime?: boolean,
) => void

function nativeTargets(
  now: number,
  limit: number,
  owners: ReturnType<typeof winners>,
  frame: Frame,
  members: Member[],
  join: number | undefined,
  shift: Adjustments,
  send: Send,
  continuing?: ReadonlyMap<string, Sent>,
) {
  const ramps = members.map((m) => ramp(m.mapping))
  const knots = ramps.flatMap(boundaries)
  const immediate = frame.animated && join === 0
  // Leave one command interval after a hard join before starting a fade.
  const fade = immediate
    ? { ...frame, end: Math.min(now + 0.05, frame.wake ?? Infinity) }
    : segment(now, owners, frame, knots, Math.min(join || limit, limit))
  let duration = immediate
    ? 0
    : frame.animated
      ? fade.end - now
      : Math.min(limit, join ?? 0, fade.end - now)
  const values = ramps.map((c) => brightness(c, fade.level))
  let wake = fade.end
  let color = shift.adaptive
    ? shift.colorAt(fade.color, fade.level, duration)
    : frame.colorOwner
      ? fade.color
      : null
  let followingSun = shift.circadian && frame.animated
  if (shift.circadian && !frame.animated && fade.level && now + duration < wake) {
    const horizon = Math.min(300, limit, wake - now - duration)
    const future = shift.colorAt(fade.color, fade.level, duration + horizon)
    followingSun = members.some(
      (m, i) => values[i] && !sameColor(memberColor(m, color), memberColor(m, future)),
    )
    // Let the requested transition land before starting solar-only work.
    if (join === undefined) {
      duration = horizon
      color = future
    }
    if (followingSun) wake = Math.min(wake, now + Math.max(duration, 0.05))
  }
  // A plain dimmer can continue its current ramp across a color-only edit
  // and its alarms. At a simultaneous time cap, plan the next brightness
  // segment independently of the color transition.
  const levelOnly = { level: owners.level, color: undefined }
  const ramping = continuing ? resolve(levelOnly, now) : undefined
  members.forEach((m, i) => {
    if (ramping?.animated && !m.chromatic && !m.kelvin) {
      const end = continuing?.get(m.id)?.end ?? now
      if (end > now) {
        wake = Math.min(wake, end)
      } else {
        const curve = ramps[i]!
        const part = segment(now, levelOnly, ramping, knots, limit)
        send(m, brightness(curve, part.level), null, part.end - now, true)
        wake = Math.min(wake, part.end)
      }
    } else send(m, values[i]!, color, duration, frame.animated || join !== undefined)
  })
  return { nativeWake: deadline(wake), followingSun }
}

function steadyTargets(
  now: number,
  state: State,
  owners: ReturnType<typeof winners>,
  members: Member[],
  shift: Adjustments,
  sent: Map<string, Sent>,
  send: Send,
): number {
  const frame = resolve(owners, now)
  let wake = frame.wake ?? Infinity
  const { switchAt } = state.intent
  if (switchAt != null) {
    if (now >= switchAt) delete state.intent.switchAt
    else if (frame.owner === "manual") return Math.min(wake, switchAt)
  }
  if (state.adopted && frame.owner === "base" && (!frame.colorOwner || frame.colorOwner === "base"))
    return wake
  state.adopted = false
  const level = owners.level?.level ?? 0
  const target = destination(level)
  const base = frame.colorOwner ? frame.color : null
  // Fixed dimmers change tint only when their steady destination changes.
  if (state.steadyTarget?.level !== target || !sameColor(state.steadyTarget.base, base)) {
    const adjusted = shift.adaptive ? shift.colorAt(frame.color, target, 0) : base
    state.steadyTarget = { level: target, base, adjusted }
  }
  for (const m of members) {
    let value: number
    if (m.kind === "binary") {
      const [output, crossing] = binary(m.mapping, now, level)
      wake = Math.min(wake, crossing)
      if (!sent.has(m.id) && m.on === Boolean(output)) continue
      value = output
    } else {
      value = brightness(ramp(m.mapping), target)
    }
    send(m, value, state.steadyTarget.adjusted)
  }
  return wake
}

function plan(
  previous: State,
  state: State,
  now: number,
  lamp: Lamp,
  shift: Adjustments,
  refresh: Refresh,
  sent: Map<string, Sent>,
): Plan {
  const commands: Command[] = []
  function send(
    member: Member,
    brightness: number,
    target: Color | null,
    duration = 0,
    retime = false,
  ) {
    const { id } = member
    const end = now + duration
    const color = brightness ? memberColor(member, target) : null
    const old = sent.get(id)
    if (
      old &&
      old.brightness === brightness &&
      sameColor(old.color, color) &&
      (!retime || old.end <= now || Math.abs(old.end - end) < 0.001)
    )
      return
    commands.push({ id, brightness, color, duration })
    sent.set(id, { id, brightness, color, end })
  }

  const { intent } = state
  const demands = active(intent, now)
  const fixedOwners = winners(steady(intent, demands), now)
  const owners = winners(demands, now)
  const frame = resolve(lamp.members.some(native) ? owners : fixedOwners, now)
  state.frame = frame
  state.brightness = publish(intent, frame)
  state.followingSun = false
  const blackout = demands.some((d) => d.source === "blackout")
  const ready = state.managed
    ? lamp.members.filter((m) => available(m) && (blackout || !state.yielded.includes(m.id)))
    : []
  const fading = ready.filter(native)
  const fixed = ready.filter((m) => !native(m))
  let wake = Infinity
  if (fading.length) {
    const last = previous.frame
    const changed = last.owner !== frame.owner || last.colorOwner !== frame.colorOwner
    let join = changed || refresh.replay ? (lamp.joinTime ?? 0.5) : undefined
    let { transition } = refresh
    if (blackout) join = 0
    else if (refresh.animationStep) {
      const key = intent.scene?.key
      // Only a visible cue can supply its own transition.
      if (key === frame.owner || key === frame.colorOwner) join = transition
      else transition = undefined
    } else if (transition !== undefined) join = transition
    else if (refresh.explicit && join === undefined && !frame.animated) join = 0

    // A switch crossing or a renewal behind a solar fade must leave the
    // running native segment alone, including its original endpoint.
    const nativeWake = previous.nativeWake ?? Infinity
    const renewal =
      refresh.explicit &&
      previous.followingSun &&
      fading.every((m) => sent.has(m.id)) &&
      !changed &&
      !refresh.replay &&
      transition === undefined &&
      !frame.animated &&
      !last.animated &&
      last.level === frame.level &&
      sameColor(last.color, frame.color) &&
      nativeWake <= (frame.wake ?? Infinity)
    if (now < nativeWake && (refresh.timed || renewal)) {
      state.followingSun = previous.followingSun
    } else {
      // Color-only cues can schedule several alarms before the next level
      // update. Other edits resume normal planning for the whole group.
      state.independentDimming = Boolean(
        (refresh.colorOnly || (refresh.timed && previous.independentDimming)) &&
        last.owner === frame.owner &&
        owners.color?.source === "scene" &&
        typeof owners.level?.level === "object" &&
        fading.some((m) => !m.chromatic && !m.kelvin),
      )
      const next = nativeTargets(
        now,
        lamp.fadeLimit ?? 60,
        owners,
        frame,
        fading,
        join,
        shift,
        send,
        state.independentDimming ? sent : undefined,
      )
      state.nativeWake = next.nativeWake
      state.followingSun = next.followingSun
    }
    wake = state.nativeWake ?? Infinity
  }
  if (fixed.length)
    wake = Math.min(wake, steadyTargets(now, state, fixedOwners, fixed, shift, sent, send))
  state.wake = deadline(wake)
  state.sent = [...sent.values()]
  return { state, commands }
}

/** Reconcile one lamp against a complete host snapshot. No reads of ambient time. */
export function step(
  previous: State | null,
  lamp: Lamp,
  now: number,
  event: Event = { type: "refresh" },
  { forecast, at = now }: { forecast?: Set<number>; at?: number } = {},
): Plan {
  if (!Number.isFinite(now) || !Number.isFinite(at) || at > now)
    throw new RangeError("Expected finite, ordered monotonic seconds")
  if (lamp.fadeLimit !== undefined && (!Number.isFinite(lamp.fadeLimit) || lamp.fadeLimit <= 0)) {
    throw new RangeError("Expected positive finite transition limit")
  }
  if (lamp.joinTime !== undefined && (!Number.isFinite(lamp.joinTime) || lamp.joinTime < 0)) {
    throw new RangeError("Invalid return time")
  }
  const shift = adjustments(lamp, now, forecast)
  const saved = event.type === "restore" ? event.preferences : undefined
  const before = !previous || saved ? initial(lamp, now, shift, saved) : previous
  const unchanged = { state: before, commands: [] }
  if (event.type === "restore" && event.defer) return unchanged
  if (event.type === "failed") {
    const sent = before.sent.filter((item) => !event.ids.includes(item.id))
    return { state: { ...before, sent }, commands: [] }
  }
  // A queued edit keeps its original start and TTL. Resolve output at dispatch time.
  const requests = before.intent.requests.filter((d) => at < (d.until ?? Infinity))
  // Copy the registry before editing it. Tracks and previous snapshots are shared read-only.
  const intent = { ...before.intent, requests }
  const state = { ...before, intent, sunAvailable: shift.sunAvailable }
  const sent = new Map(before.sent.map((item) => [item.id, item]))
  let refresh: Refresh = {}

  switch (event.type) {
    case "observe": {
      const member = lamp.members.find((m) => m.id === event.id)
      if (!member) throw new RangeError("Unknown member")
      if (event.reason === "report" && state.managed) {
        const last = sent.get(member.id)
        if (
          last &&
          last.end <= now &&
          (member.on !== Boolean(last.brightness) ||
            (member.brightness != null && member.brightness !== last.brightness))
        )
          sent.delete(member.id)
        if (!shift.adaptive && member.on && !state.frame.colorOwner && member.color !== undefined) {
          rememberColor(intent, member.color)
        }
        state.sent = [...sent.values()]
        return { state, commands: [] }
      }
      if (event.reason === "direct" && state.managed && !state.yielded.includes(member.id)) {
        state.yielded = [...state.yielded, member.id]
      }
      sent.delete(member.id)
      refresh.replay = available(member)
      break
    }
    case "sun":
      if (
        !shift.circadian ||
        !state.managed ||
        (state.followingSun && before.sunAvailable && shift.sunAvailable)
      )
        return unchanged
      break
    case "curves":
      delete state.steadyTarget
      break
    case "tick":
      refresh.timed = true
      break
    case "refresh":
      break
    case "restore":
      // A restored lamp has no previous published frame. Join even a steady target.
      refresh.replay = true
      if (event.preferences.scene) {
        refresh = apply(
          intent,
          now,
          { type: "scene", ...event.preferences.scene, keepManual: true, cues: event.cues },
          0,
        )
      }
      break
    default:
      // At restart no live or registry capabilities may be available yet.
      if (
        (event.type === "pulse" || (event.type === "scene" && !event.resume)) &&
        !lamp.members.some(native)
      )
        return unchanged
      if (event.type === "cues" && event.key !== intent.scene?.key) return unchanged
      refresh = apply(intent, at, event, lamp.defaultTransition ?? 1)
      if (event.type === "manual" && refresh.transition !== undefined)
        refresh.transition = Math.max(0, refresh.transition - (now - at))
      if (event.type === "manual" || (event.type === "scene" && event.key === undefined))
        state.yielded = []
      state.managed ||=
        event.type === "scene" || active(intent, at).some((d) => d.source !== "base")
      if (at < now) intent.requests = intent.requests.filter((d) => now < (d.until ?? Infinity))
  }
  if (!state.managed && previous) observeBase(intent, lamp.members, shift.adaptive)
  return plan(before, state, now, lamp, shift, refresh, sent)
}
