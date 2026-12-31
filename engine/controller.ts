import { oklab, type Color as AnimationColor } from "./animation/color.ts"
import { tintColor } from "./animation/scene.ts"
import { COMMAND_GAP, manualTint, planCurve, redshift, target } from "./animation/render.ts"
import { sameColor, type Color } from "./color.ts"
import { adopt, binary, boundaries, brightness, inputLevel, ramp, type Mapping } from "./layout.ts"
import { deadline } from "./math.ts"
import { currentTarget, type Transition } from "./native.ts"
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
  rememberColor,
  steady,
  type Change,
  type Edit,
  type Intent,
  type Target,
} from "./requests.ts"
import {
  baseline,
  destination,
  resolve,
  sample,
  segment,
  winners,
  type Frame,
  type Winners,
} from "./timing.ts"

export type Event =
  | Edit
  | { type: "refresh" | "tick" | "sun" | "curves" }
  | { type: "observe"; id: string; reason: "report" | "direct" | "availability" }
  | {
      type: "restore"
      base: Target
      manual?: Target
      blackouts?: string[]
      defer?: boolean
      learnColor?: boolean
      overrides?: Intent["overrides"]
    }

interface Sent extends Transition {
  readonly id: string
  readonly deferred?: { joinEnd?: number }
}
type SteadyTarget = { level: number; base: Color | null; adjusted: Color | null }

export interface State {
  managed: boolean
  adopted: boolean
  learnColor: boolean
  yielded: readonly string[]
  nativeWake: number | null
  followingSun: boolean
  steadyTarget?: SteadyTarget
  intent: Intent
  frame: Frame
  sunAvailable: boolean
  sent: readonly Sent[]
  wake: number | null
}

export interface StepOptions {
  forecast?: Set<number>
  at?: number
  failed?: readonly string[]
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

function initial(
  lamp: Lamp,
  now: number,
  shift: Adjustments,
  saved?: Extract<Event, { type: "restore" }>,
): State {
  const intent = emptyIntent()
  if (saved) {
    intent.overrides = saved.overrides ?? []
    adoptBase(intent, saved.base.level ?? 0, saved.base.color)
    if (saved.manual) intent.requests.push({ key: "manual", source: "manual", ...saved.manual })
    for (const key of saved.blackouts ?? [])
      intent.requests.push({ key, source: "blackout", level: 0 })
  } else observeBase(intent, lamp.members, shift.adaptive)
  const frame = resolve(winners(intent.requests, now), now)
  return {
    intent,
    frame,
    managed: !!saved,
    adopted: !saved,
    learnColor: (!saved || !!saved.learnColor) && !shift.adaptive,
    yielded: [],
    nativeWake: null,
    wake: null,
    sent: [],
    followingSun: false,
    sunAvailable: shift.sunAvailable,
  }
}

// All targets for a step share the same command history, color shift and clock.
function outputs(state: State, now: number, shift: Adjustments, sent: Map<string, Sent>) {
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
    // After any tint command even a later plain turn-on can echo it.
    if (color !== null) state.learnColor = false
    commands.push({ id, brightness, color, duration })
    sent.set(id, { id, from: currentTarget(member, old, now), brightness, color, at: now, end })
  }

  return { state, now, shift, sent, commands, send }
}

type Outputs = ReturnType<typeof outputs>

function curveTargets(
  { state, now, shift, sent, send }: Outputs,
  owners: Winners,
  members: Member[],
  limit: number,
  change: Change["type"],
  join?: number,
) {
  const curve = owners.level?.curve ?? owners.color?.curve
  const sceneOnly = !owners.pulse && owners.level === owners.color
  // The other channel can change owners before the curve ends.
  let wake = state.frame.wake ?? Infinity
  limit = Math.min(limit, wake - now)
  for (const member of members) {
    const old = sent.get(member.id)
    // A settings refresh can replan a return, but only a new owner or
    // replacement scene can discard it without supplying another deadline.
    const pending =
      owners.pulse || change === "join" || change === "scene" ? undefined : old?.deferred?.joinEnd
    if (old && now < old.at + COMMAND_GAP) {
      if (change !== "tick") {
        const joinEnd = join === undefined ? pending : now + Math.min(join, limit)
        sent.set(member.id, { ...old, deferred: { joinEnd } })
      }
      wake = Math.min(wake, old.at + COMMAND_GAP)
      continue
    }
    if (change === "tick" && old && !old.deferred && old.end > now) {
      wake = Math.min(wake, old.end)
      continue
    }
    // A postponed return still has to land at its original virtual time.
    const remaining = join ?? (pending === undefined ? undefined : Math.max(0, pending - now))
    if (old?.deferred) sent.set(member.id, { ...old, deferred: undefined })
    let horizon = Math.min(remaining || limit, limit)
    // A manual fade still follows this member's calibration while the scene supplies tint.
    if (
      !owners.pulse &&
      typeof owners.level?.level === "object" &&
      member.mapping &&
      state.frame.animated
    ) {
      const knots = boundaries(ramp(member.mapping))
      horizon = segment(now, owners, state.frame, knots, horizon).end - now
    }
    const joining = sceneOnly && !!remaining
    const plan = planCurve(
      owners,
      now,
      horizon,
      shift,
      member,
      currentTarget(member, old, now),
      joining,
    )
    const { from, to, seconds } = plan
    // A discontinuity belongs to the new interval. Leave the logical clock
    // running during the device gap and replan the remainder on the next tick.
    const entering = !owners.pulse && curve && !curve.continuous && (!old || old.at < curve.start)
    const jump = old
      ? old.end > now || old.brightness !== from.brightness || !sameColor(old.color, from.color)
      : member.on || from.brightness !== 0
    if (jump && (remaining === 0 || (remaining === undefined && entering))) {
      send(member, from.brightness, from.color, 0, true)
      wake = Math.min(wake, seconds > 0 ? now + COMMAND_GAP : Infinity)
    } else {
      send(member, to.brightness, to.color, seconds || Math.min(remaining ?? 0, limit), true)
      wake = Math.min(wake, plan.wake)
    }
  }
  state.nativeWake = deadline(wake)
  state.followingSun = shift.circadian
}

function nativeTargets(
  { state, now, shift, send }: Outputs,
  owners: Winners,
  members: Member[],
  limit: number,
  join?: number,
) {
  const { frame } = state
  const ramps = members.map((m) => ramp(m.mapping))
  const knots = ramps.flatMap(boundaries)
  // An interruption must not restart the duration cap on a running tint segment.
  const tintEnd = owners.color?.tint?.end
  if (tintEnd !== undefined && tintEnd > now) join ??= tintEnd - now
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
  members.forEach((m, i) =>
    send(m, values[i]!, color, duration, frame.animated || join !== undefined),
  )
  state.nativeWake = deadline(wake)
  state.followingSun = followingSun
}

function steadyTargets(
  { state, now, shift, sent, send }: Outputs,
  owners: Winners,
  members: Member[],
): number {
  const frame = resolve(owners, now)
  let wake = frame.wake ?? Infinity
  const switchAt = owners.level?.switchAt
  if (switchAt !== undefined && now < switchAt) return Math.min(wake, switchAt)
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

function plan(previous: State, output: Outputs, lamp: Lamp, change: Change): Plan {
  const { state, now, sent } = output
  const { intent } = state
  const demands = active(intent, now)
  const fixedOwners = winners(steady(demands), now)
  const owners = winners(demands, now)
  const frame = resolve(lamp.members.some(native) ? owners : fixedOwners, now)
  state.frame = frame
  state.followingSun = false
  const blackout = demands.some((d) => d.source === "blackout")
  const ready = state.managed
    ? lamp.members.filter((m) => available(m) && (blackout || !state.yielded.includes(m.id)))
    : []
  const fading = ready.filter(native)
  const fixed = ready.filter((m) => !native(m))
  let wake = Infinity
  if (fading.length) {
    const limit = lamp.fadeLimit ?? 60
    const joinTime = Math.min(lamp.joinTime ?? 0.5, limit)
    const last = previous.frame
    // A natural pulse endpoint already lands on the running baseline.
    const finished = last.pulseUntil !== undefined && last.pulseUntil <= now
    const rejoin =
      !owners.pulse &&
      (change.type === "join" ||
        (!finished && (last.owner !== frame.owner || last.colorOwner !== frame.colorOwner)))
    const cues = "cues" in change ? change.cues : undefined
    // Only the visible scene can supply a transition.
    const visible =
      !owners.pulse &&
      cues?.length &&
      (owners.level?.source === "scene" || owners.color?.source === "scene")
    let join = !owners.pulse && change.type === "edit" ? change.transition : undefined
    if (visible) {
      if (change.type === "scene") {
        if (change.resume) join = joinTime
        else if (!intent.scene?.entry) join = 0
      } else if (cues.some((cue) => !cue.duration) && now >= (intent.scene?.entry?.end ?? 0)) {
        join = 0
      } else if (rejoin && owners.level === owners.color && owners.level?.curve?.continuous) {
        // An override can expire on the same tick as a stitched scene cue.
        join = joinTime
      }
    }

    // A switch crossing or a renewal behind a solar fade must leave the
    // running native segment alone, including its original endpoint.
    const nativeWake = previous.nativeWake ?? Infinity
    const renewal =
      (change.type === "edit" || cues !== undefined) &&
      previous.followingSun &&
      fading.every((m) => sent.has(m.id)) &&
      !rejoin &&
      join === undefined &&
      !frame.animated &&
      !last.animated &&
      last.level === frame.level &&
      sameColor(last.color, frame.color) &&
      nativeWake <= (frame.wake ?? Infinity)
    if (now < nativeWake && (change.type === "tick" || renewal)) {
      state.followingSun = previous.followingSun
    } else {
      if (blackout) join = 0
      else if (!visible && join === undefined) {
        if (rejoin) join = joinTime
        else if (change.type === "edit" && !frame.animated) join = 0
      }
      // An off or brightness-only lamp has no scene tint to render.
      const sceneTint =
        owners.color?.curve &&
        (frame.animated || frame.level) &&
        fading.some((m) => m.chromatic || m.xy || m.kelvin)
      if (owners.pulse || owners.level?.curve || sceneTint) {
        curveTargets(output, owners, fading, limit, rejoin ? "join" : change.type, join)
      } else nativeTargets(output, owners, fading, limit, join)
    }
    wake = state.nativeWake ?? Infinity
  }
  if (fixed.length) wake = Math.min(wake, steadyTargets(output, fixedOwners, fixed))
  state.wake = deadline(wake)
  state.sent = [...sent.values()]
  return { state, commands: output.commands }
}

// Follow the same native segments under a pulse. At a calibration boundary
// the next fade starts from the preceding destination, or no tint for bulbs
// that were still dark. Never use an in-flight pulse as that origin.
function trackTint(
  before: State,
  intent: Intent,
  lamp: Lamp,
  sent: Map<string, Sent>,
  now: number,
  shift: Adjustments,
) {
  const index = intent.requests.findIndex((d) => d.key === "manual")
  const manual = intent.requests[index]
  if (!manual?.tint || manual.color === undefined) return
  const previous = manual.tint
  const starting = !before.intent.requests.includes(manual)
  const at = starting ? previous.start : now
  if (!starting && (now < previous.end || previous.destination === undefined)) return
  const end = starting ? previous.end : sample(manual.level ?? 0, now)[1]
  if (!Number.isFinite(end)) return
  const owners = winners(active(intent, at), at)
  if (!starting && (owners.level?.level !== manual.level || owners.color?.tint !== previous)) return
  const tint = { ...previous, start: at, end, from: starting ? previous.from : manual.color }
  const members = lamp.members.filter((m) => native(m) && available(m))
  // Scene overrides keep their full tint deadline across shorter commands.
  if (!owners.level?.curve) {
    const knots = members.flatMap((m) => boundaries(ramp(m.mapping)))
    const base = { ...owners, pulse: undefined }
    const limit = Math.min(tint.end - at, lamp.fadeLimit ?? 60)
    const first = segment(at, base, baseline(base, at), knots, limit)
    tint.end = Math.min(at + limit, first.end)
    tint.destination = {
      level: first.level,
      color: shift.adaptive
        ? shift.colorAt(manual.color, first.level, tint.end - at)
        : manual.color,
    }
  }
  const old = starting ? winners(active(before.intent, at), at) : owners
  // A late tick does not change the endpoint of the preceding command.
  const frame = baseline(old, starting ? at : previous.end)
  const origins: Record<string, Color | null> = {}
  for (const member of members) {
    if (before.frame.pulseUntil === undefined)
      origins[member.id] = currentTarget(member, sent.get(member.id), at).color
    else if (!brightness(ramp(member.mapping), frame.level)) origins[member.id] = null
    else if (!starting) origins[member.id] = memberColor(member, previous.destination!.color)
    else if (frame.sceneColor)
      origins[member.id] = target(
        redshift([frame.sceneColor], 0, shift, old.level?.curve ? undefined : () => frame.level)[0],
        member,
        frame.level,
      ).color
    else origins[member.id] = manualTint(old.color, member, shift, frame.level, at, 0)
  }
  intent.requests[index] = { ...manual, tint: { ...tint, origins } }
}

// Freeze an interrupted transition once, across subsequent cue boundaries.
// A notification is temporary and must never become part of its own backdrop.
function entryOrigins(
  before: State,
  lamp: Lamp,
  sent: Map<string, Sent>,
  at: number,
  mapping?: Mapping,
) {
  const origins: Record<string, AnimationColor> = {}
  if (before.frame.pulseUntil !== undefined) return origins
  for (const member of lamp.members) {
    if (!native(member) || !available(member)) continue
    const { color, brightness } = currentTarget(member, sent.get(member.id), at)
    const level = inputLevel(brightness / 255, member.mapping)
    const input = inputLevel(level, mapping)
    origins[member.id] = color ? tintColor(color, input) : oklab(Math.cbrt(input), 0, 0)
  }
  return origins
}

/** Reconcile one lamp against a complete host snapshot. No reads of ambient time. */
export function step(
  previous: State | null,
  lamp: Lamp,
  now: number,
  event: Event = { type: "refresh" },
  { forecast, at = now, failed }: StepOptions = {},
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
  const saved = event.type === "restore" ? event : undefined
  if (failed?.length && previous) {
    previous = { ...previous, sent: previous.sent.filter(({ id }) => !failed.includes(id)) }
  }
  const before = !previous || saved ? initial(lamp, now, shift, saved) : previous
  const unchanged = { state: before, commands: [] }
  if (event.type === "restore" && event.defer) return unchanged
  // A queued edit keeps its original start and TTL. Resolve output at dispatch time.
  const requests = before.intent.requests.filter((d) => at < (d.until ?? Infinity))
  // Copy the registry before editing it. Tracks and previous snapshots are shared read-only.
  const intent = { ...before.intent, requests }
  const state = { ...before, intent, sunAvailable: shift.sunAvailable }
  const sent = new Map(before.sent.map((item) => [item.id, item]))
  let change: Change = { type: "refresh" }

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
        // A first plain turn-on can reveal the bulb's previously unknown color.
        if (
          state.learnColor &&
          member.on &&
          !state.frame.colorOwner &&
          member.color !== undefined
        ) {
          rememberColor(intent, member.color)
        }
        state.sent = [...sent.values()]
        return { state, commands: [] }
      }
      if (event.reason === "direct" && state.managed && !state.yielded.includes(member.id)) {
        state.yielded = [...state.yielded, member.id]
      }
      sent.delete(member.id)
      if (available(member)) change = { type: "join" }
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
      change = { type: "tick" }
      break
    case "refresh":
      break
    case "restore":
      // A restored lamp has no previous published frame. Join even a steady target.
      change = { type: "join" }
      break
    default:
      // At restart no live or registry capabilities may be available yet.
      if (
        (event.type === "pulse" || (event.type === "scene" && !event.resume)) &&
        !lamp.members.some(native)
      )
        return unchanged
      if (event.type === "cues" && event.key !== intent.scene?.key) return unchanged
      change = apply(intent, at, event, lamp.defaultTransition ?? 1)
      if (event.type === "scene" && intent.scene?.entry) {
        intent.scene.entry = {
          ...intent.scene.entry,
          origins: entryOrigins(before, lamp, sent, at, event.mapping),
        }
      }
      if (change.type === "edit" && change.transition !== undefined)
        change.transition = Math.max(0, change.transition - (now - at))
      if (event.type === "manual" || (event.type === "scene" && event.key === undefined))
        state.yielded = []
      state.managed ||=
        event.type === "scene" || active(intent, at).some((d) => d.source !== "base")
  }
  if (at < now) intent.requests = intent.requests.filter((d) => now < (d.until ?? Infinity))
  if (!state.managed && previous) observeBase(intent, lamp.members, shift.adaptive)
  trackTint(before, intent, lamp, sent, now, shift)
  return plan(before, outputs(state, now, shift, sent), lamp, change)
}
