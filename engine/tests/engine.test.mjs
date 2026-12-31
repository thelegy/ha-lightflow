import assert from "node:assert/strict"
import test from "node:test"
import { adjustColor, asXY, evaluate } from "../color.ts"
import { black, hsb, oklab } from "../animation/index.ts"
import { step } from "@lightflow/engine"

const desk = { id: "desk", kind: "fade", on: false, kelvin: [2700, 6500], chromatic: true }
const dimmer = { id: "dim", kind: "fade", on: true, brightness: 51 }
const lamp = { members: [desk], circadian: false, defaultTransition: 0 }
const tick = { type: "tick" }
const rise = { at: 0, points: [black, oklab(Math.cbrt(0.8), 0, 0)], duration: 15 }
const scene = { type: "scene", effect: "test", cues: [rise] }

test("color subdivisions leave a dimmer on its original schedule across the fade limit", () => {
  const rig = { ...lamp, members: [dimmer, desk], fadeLimit: 10, joinTime: 0 }
  const start = step(null, rig, 0, {
    ...scene,
    cues: [{ at: 0, points: [hsb(0), hsb(240)], duration: 15 }],
  })
  const moving = step(start.state, rig, start.state.wake, tick)
  const [level, tint] = moving.commands
  assert.ok(tint.duration < level.duration && level.duration <= 10)
  const early = step(moving.state, rig, moving.state.wake, tick)
  assert.deepEqual(
    early.commands.map((c) => c.id),
    ["desk"],
  )
  assert.deepEqual(early.state.sent[0], moving.state.sent[0])
  const continued = step(early.state, rig, early.state.sent[0].end, tick)
  assert.ok(continued.commands.some((c) => c.id === "dim" && c.duration <= 10))
})

test("curve targets apply calibration per member and finish on the same deadline", () => {
  const rgb = { ...desk, mapping: { points: [[40, 35]], maximum: 70 } }
  const rig = { ...lamp, members: [dimmer, rgb] }
  let plan = step(null, rig, 0, { ...scene, effect: "spectrum" })
  for (let i = 0; i < 100 && plan.state.wake !== null; i++) {
    const t = plan.state.wake
    assert.ok(t > 0 && t <= 15)
    plan = step(plan.state, rig, t, tick)
  }
  assert.equal(plan.state.wake, null)
  assert.deepEqual(
    plan.state.sent.map((c) => c.end),
    [15, 15],
  )
  assert.deepEqual(
    plan.state.sent.map((c) => c.brightness),
    [204, 149],
  )
})

test("manual off blocks automation, cancels a waking pulse and yields to dashboard playback", () => {
  const off = { type: "manual", level: 0 }
  const bell = { type: "pulse", key: "bell" }
  const dark = step(null, lamp, 0, off).state
  const auto = step(dark, lamp, 0, { ...scene, key: "auto" }).state
  assert.equal(auto.frame.owner, "manual")
  assert.equal(step(auto, lamp, 0, bell).state.wake, null)
  const waking = step(auto, lamp, 0, { ...bell, wake: true }).state
  assert.equal(waking.frame.owner, "bell")
  const stopped = step(waking, lamp, 0.4, off).state
  assert.equal(stopped.frame.owner, "manual")
  assert.equal(stopped.wake, null)
  assert.equal(step(stopped, lamp, 1, scene).state.frame.owner, "scene")
})

test("the virtual slider scales each raw cue without changing the animation clock", () => {
  const steady = step(null, lamp, 0, { type: "manual", level: 0.6, color: 3200 }).state
  const playing = step(steady, lamp, 1, {
    ...scene,
    lastLevel: 0.6,
    cues: [{ at: 1, duration: 10, points: [black, hsb(120)] }],
  }).state
  const dimmed = step(playing, lamp, 6, {
    type: "manual",
    level: 0.4,
    color: 3200,
    changed: ["level"],
  })
  assert.equal(playing.intent.requests.find((r) => r.key === "manual").level, 0.6)
  assert.equal(dimmed.state.frame.owner, "scene")
  assert.equal(dimmed.commands[0].brightness, 13) // 255 × 0.4 × 0.5³ halfway through the cue.
  assert.deepEqual(dimmed.commands[0].color, [120, 100])
  const next = step(dimmed.state, lamp, 11, {
    type: "cues",
    key: "scene",
    cues: [{ at: 11, duration: 0, points: [hsb(240, 1, 0.5)] }],
  })
  assert.equal(next.commands[0].brightness, 51)
  assert.deepEqual(next.commands[0].color, [240, 100])
  const stopped = step(next.state, lamp, 12, { type: "manual", stopScene: true })
  assert.deepEqual(stopped.commands, [{ id: "desk", brightness: 102, color: 3200, duration: 0 }])
  assert.equal(stopped.state.wake, null)
})

test("a new backdrop during a pulse leaves its expiry unchanged", () => {
  const active = step(null, lamp, 0, scene)
  const pulse = step(active.state, lamp, 1, { type: "pulse", key: "bell" })
  const hidden = step(pulse.state, lamp, 1.1, {
    type: "cues",
    key: "scene",
    cues: [{ at: 1.1, points: [oklab(Math.cbrt(0.9), 0, 0)], duration: 0 }],
  })
  assert.equal(hidden.state.frame.owner, "bell")
  assert.equal(hidden.state.intent.requests.find((d) => d.key === "bell").until, 3)
  const back = step(hidden.state, lamp, 3, tick)
  assert.equal(back.state.frame.owner, "scene")
  // A missed final leg catches up immediately.
  assert.equal(back.commands[0].duration, 0)
  assert.ok(Math.abs(back.commands[0].brightness - 229.5) <= 0.5)
})

test("renewal keeps tie order and each inhibitor must be released", () => {
  const motion = { type: "request", key: "a", level: 1 }
  const inhibit = { type: "inhibit", key: "x", sources: ["motion"] }
  let state = step(null, lamp, 0, motion).state
  state = step(state, lamp, 1, { ...motion, key: "b", level: 0.3 }).state
  state = step(state, lamp, 2, { ...motion, color: 4900 }).state
  assert.equal(state.frame.owner, "b")
  assert.equal(state.frame.colorOwner, "a")
  state = step(state, lamp, 3, inhibit).state
  state = step(state, lamp, 4, { ...inhibit, key: "y" }).state
  state = step(state, lamp, 5, { type: "release", key: "x" }).state
  assert.equal(state.frame.level, 0)
  const back = step(state, lamp, 6, { type: "release", key: "y" })
  assert.equal(back.commands[0].brightness, 76) // 30% rounds to even, as in HA.
  assert.equal(back.state.wake, 91)
  assert.equal(step(back.state, lamp, 91, tick).state.frame.owner, "a")
})

test("deduplicate clamped targets until a new deadline or a conflicting report after landing", () => {
  const edit = { type: "manual", level: 1, color: 2300, transition: 10 }
  const first = step(null, lamp, 0, edit)
  assert.equal(first.commands[0].color, 2700)
  assert.deepEqual(step(first.state, lamp, 0, { ...edit, color: 2000 }).commands, [])
  const shortened = step(first.state, lamp, 1, { ...edit, transition: 2 })
  assert.equal(shortened.commands[0].duration, 2)
  const report = { type: "observe", reason: "report", id: "desk" }
  const echo = step(shortened.state, lamp, 2, report)
  const landed = step(echo.state, lamp, 3, tick)
  assert.deepEqual(landed.commands, [])
  const stale = step(landed.state, lamp, 4, report)
  assert.equal(step(stale.state, lamp, 4).commands.length, 1)
})

test("a restored scene waits for offline capabilities and rejoins in phase", () => {
  const offline = { members: [{ id: "desk", kind: "binary", available: false, on: false }] }
  const waiting = step(null, offline, 0, { type: "restore", base: { level: 0 }, defer: true })
  const restored = step(waiting.state, offline, 0, { ...scene, resume: true })
  assert.equal(restored.state.wake, null)
  assert.deepEqual(restored.commands, [])
  const back = step(restored.state, lamp, 10, {
    type: "observe",
    id: "desk",
    reason: "availability",
  })
  assert.equal(back.state.frame.owner, "scene")
  assert.equal(back.commands[0].duration, 0.5)
  assert.equal(back.commands[0].brightness, Math.round(255 * 0.8 * (10.5 / 15) ** 3))
})

test("losing the solar forecast cancels an interpolated daylight fade", () => {
  const sunny = {
    members: [desk],
    sun: [
      [0, 12],
      [1000, 15],
    ],
    defaultTransition: 0,
  }
  const on = step(null, sunny, 0, { type: "manual", level: 1 })
  const following = step(on.state, sunny, 0.1, tick)
  assert.equal(following.commands[0].color, 3862)
  const lost = step(following.state, { members: [desk] }, 20, { type: "sun" })
  assert.equal(lost.commands[0].color, 3850)
  assert.equal(lost.state.wake, null)
})

test("invalid edits leave the last snapshot untouched", () => {
  const state = step(null, lamp, 0, scene).state
  const before = structuredClone(state)
  for (const event of [
    { type: "release", key: "base" },
    { type: "request", key: "manual", level: 1 },
    { type: "manual", transition: -1 },
    { type: "cues", key: "scene", cues: [{ at: 0, level: 0.9, duration: 1 }] },
    { type: "cues", key: "scene", cues: [rise, { ...rise, at: 1 }] },
  ])
    assert.throws(() => step(state, lamp, 0, event), RangeError)
  assert.deepEqual(state, before)
})

test("color conversions and non-linear curves match the original HA outputs", () => {
  assert.deepEqual(asXY(2700), { x: 0.525, y: 0.388 })
  assert.deepEqual(asXY([300, 50]), { x: 0.368, y: 0.204 })
  assert.deepEqual(adjustColor([300, 50], 0, 0.5), [357.149, 64.159])
  assert.deepEqual(adjustColor({ x: 0.5, y: 0.49 }, 0, 0.2), [37.506, 100])
  const curve = [
    [0.02, 0.25, 0.25, 0.7, 0.4, 0.8],
    [0.7, 0.82, 0.9, 0.95, 1, 1],
  ]
  assert.ok(Math.abs(evaluate(curve, 0.5) - 0.8110475953) < 1e-8)
})
