import assert from "node:assert/strict"
import test from "node:test"
import { compositeLevel, estimate, mapComposite, preferences, step } from "../index.ts"
import { track } from "../timing.ts"

const desk = { id: "desk", kind: "fade", on: false, kelvin: [2700, 6500], chromatic: true }
const lamp = { members: [desk], circadian: false, defaultTransition: 0 }
const tick = { type: "tick" }
const scene = {
  type: "scene",
  effect: "breathe",
  cues: [
    { at: 0, level: 0.2, duration: 0 },
    { at: 0, level: 0.8, duration: 30 },
  ],
}
const on = { type: "manual", level: 1 }
const off = { type: "manual", level: 0 }
const blackout = { type: "request", key: "sleep", source: "blackout" }

test("a color-only cue leaves an in-flight dimmer alone through the next alarm", () => {
  const dimmer = { id: "dim", kind: "fade", on: true, brightness: 51 }
  const color = { ...desk, on: true, brightness: 51, color: [0, 100] }
  for (const duration of [0, 2]) {
    for (const members of [[dimmer], [dimmer, color]]) {
      const rig = { ...lamp, members }
      const start = step(null, rig, 0, {
        type: "scene",
        effect: "test",
        key: "show",
        cues: [{ at: 0, level: 0.8, duration: 15 }],
      })
      assert.deepEqual(start.commands[0], { id: "dim", brightness: 204, color: null, duration: 15 })
      const change = step(JSON.parse(JSON.stringify(start.state)), rig, 5, {
        type: "cues",
        key: "show",
        cues: [{ at: 5, color: [120, 100], duration }],
      })
      const next = step(change.state, rig, change.state.wake, tick)
      assert.deepEqual(
        change.commands.map((c) => c.id),
        members.slice(1).map((m) => m.id),
      )
      assert.deepEqual(
        next.commands.map((c) => c.id),
        members.slice(1).map((m) => m.id),
      )
      assert.equal(next.state.wake, 15)
      assert.deepEqual(next.state.frame.color, [120, 100])
      const stop = step(next.state, rig, 8, {
        type: "cues",
        key: "show",
        cues: [{ at: 8, level: 0.1, duration: 0 }],
      })
      assert.deepEqual(stop.commands[0], { id: "dim", brightness: 26, color: null, duration: 0 })
    }
  }
})

test("a short color alarm cannot move a dimmer's hardware deadline", () => {
  const rig = {
    ...lamp,
    members: [{ id: "dim", kind: "fade", on: true, brightness: 51 }],
    fadeLimit: 10,
  }
  const start = step(null, rig, 0, {
    type: "scene",
    key: "show",
    effect: "test",
    cues: [{ at: 0, level: 0.8, duration: 15 }],
  })
  assert.equal(start.commands[0].duration, 10)
  const change = step(start.state, rig, 5, {
    type: "cues",
    key: "show",
    cues: [{ at: 5, color: 4000, duration: 2 }],
  })
  assert.deepEqual(change.commands, [])
  const early = step(change.state, rig, change.state.wake, tick)
  assert.deepEqual(early.commands, [])
  assert.equal(early.state.wake, 10)
  // A cue can be due on the exact same turn as a device deadline.
  for (const duration of [0, 1, 6]) {
    const continued = step(early.state, rig, 10, {
      type: "cues",
      key: "show",
      cues: [{ at: 10, color: 2400, duration }],
    })
    assert.deepEqual(continued.commands, [{ id: "dim", brightness: 204, color: null, duration: 5 }])
  }
})

test("joint cues still share calibration crossings and their original deadlines", () => {
  const plain = { id: "dim", kind: "fade", on: true, brightness: 51 }
  const rgb = {
    ...plain,
    id: "rgb",
    chromatic: true,
    color: [0, 80],
    mapping: { points: [[40, 35]] },
  }
  const rig = { ...lamp, members: [plain, rgb] }
  const joined = step(null, rig, 0, {
    type: "scene",
    effect: "spectrum",
    key: "show",
    cues: [
      { at: 0, level: 0.8, duration: 15 },
      { at: 0, color: [120, 80], duration: 9 },
    ],
  })
  assert.equal(joined.state.wake, 0.5)
  const crossing = step(joined.state, rig, 0.5, tick)
  assert.equal(crossing.commands[0].brightness, 102)
  assert.equal(crossing.commands[0].duration, crossing.commands[1].duration)
  const turn = step(crossing.state, rig, crossing.state.wake, tick)
  assert.equal(turn.state.wake, 9)
  assert.equal(turn.commands[0].duration, turn.commands[1].duration)
})

test("adoption is passive, inverts a cap and does not learn adjusted white", () => {
  const members = [{ ...desk, on: true, brightness: 128, color: 4000, mapping: { maximum: 50 } }]
  const observed = step(null, { ...lamp, members }, 0)
  assert.deepEqual(observed.commands, [])
  assert.equal(observed.state.brightness, 255)
  assert.equal(observed.state.frame.color, 4000)
  const restored = step(null, { members, sun: 30 }, 1, {
    type: "restore",
    preferences: preferences(observed.state.intent),
    cues: [],
  })
  assert.equal(restored.commands[0].color, 5000)
  assert.equal(restored.commands[0].brightness, 128)
})

test("manual off survives automated playback, dashboard selection takes over, off cancels pulses", () => {
  const dark = step(null, lamp, 0, off).state
  const auto = step(dark, lamp, 0, { ...scene, key: "auto" }).state
  assert.equal(auto.frame.owner, "manual")
  assert.equal(auto.wake, null)
  const ignored = step(auto, lamp, 0, { type: "pulse", key: "bell" }).state
  assert.equal(ignored.brightness, 0)
  const waking = step(ignored, lamp, 0, { type: "pulse", key: "bell", wake: true }).state
  assert.equal(waking.frame.owner, "bell")
  const stopped = step(waking, lamp, 0.4, off).state
  assert.equal(stopped.frame.owner, "manual")
  assert.equal(stopped.wake, null)
  const selected = step(stopped, lamp, 1, scene)
  assert.equal(selected.state.frame.owner, "scene")
  assert.equal(selected.commands[0].brightness, 59)
})

test("hidden scene cues progress without retriggering or retiming the pulse", () => {
  const active = step(null, lamp, 0, scene).state
  const pulse = step(active, lamp, 1, { type: "pulse", key: "bell" }).state
  const hidden = step(pulse, lamp, 1.1, {
    type: "cues",
    key: "scene",
    cues: [
      { at: 1.1, level: 0.9, duration: 0 },
      { at: 1.1, color: 3500, duration: 0 },
    ],
  })
  assert.deepEqual(hidden.commands, [])
  assert.equal(hidden.state.wake, pulse.wake)
  assert.equal(estimate(hidden.state.intent, 1.2, "scene").level, 0.9)
  const returned = step(hidden.state, lamp, 3, tick)
  assert.deepEqual(returned.commands, [{ id: "desk", brightness: 230, color: 3500, duration: 0.5 }])
  const removed = step(returned.state, lamp, 4, { type: "release", key: "scene" })
  const stale = step(removed.state, lamp, 5, {
    type: "cues",
    key: "scene",
    cues: [{ at: 5, level: 1, duration: 0 }],
  })
  assert.deepEqual(stale, { state: removed.state, commands: [] })
})

test("held dashboard target survives replacement and restore, transient masks and leases drop", () => {
  const fixed = { id: "fixed", kind: "dimmer", on: false }
  const mixed = { ...lamp, members: [desk, fixed] }
  let state = null
  for (const event of [
    { type: "manual", level: 0.3, color: [30, 80] },
    scene,
    { ...scene, key: "next" },
    { type: "request", key: "pir", level: 0.8 },
    { type: "inhibit", key: "movie", sources: ["scene"] },
    blackout,
    { ...blackout, key: "timed", ttl: 5 },
  ])
    state = step(state, mixed, 0, event).state
  const saved = JSON.parse(JSON.stringify(preferences(state.intent)))
  assert.deepEqual(saved, {
    base: { level: 0 },
    held: { level: 0.3, color: [30, 80] },
    lastLevel: 0.3,
    blackouts: ["sleep"],
    scene: { key: "next", effect: "breathe" },
  })
  const restored = step(null, mixed, 2, {
    type: "restore",
    preferences: saved,
    cues: scene.cues,
  }).state
  assert.equal(restored.frame.owner, "sleep")
  const released = step(restored, mixed, 3, { type: "release", key: "sleep" })
  assert.equal(released.state.frame.owner, "next")
  assert.equal(estimate(released.state.intent, 3, "steady").level, 0.3)
  const cleared = step(released.state, mixed, 4, { type: "release", key: "next" })
  assert.equal(estimate(cleared.state.intent, 4, "steady").level, 0)
})

test("a mapped group retarget uses the in-flight level, including across serialization", () => {
  const group = [
    { id: "first", mapping: { end: 50 } },
    { id: "last", mapping: { start: 50 } },
    { id: "relay", mapping: { threshold: 60 } },
  ]
  assert.equal(
    compositeLevel([
      { ...group[0], level: 1 },
      { ...group[1], level: 0 },
    ]),
    0.5,
  )
  const first = mapComposite(group, 0, 0, 1, 10)
  assert.equal(first.targets[2].switchAt, 6)
  const next = mapComposite(group, 2, 1, 0.9, 7, JSON.parse(JSON.stringify(first.ramp)))
  assert.equal(next.targets[1].level, 204 / 255)
  assert.ok(Math.abs(next.targets[2].switchAt - 6) < 1e-8)
  const relay = { members: [{ id: "relay", kind: "binary", on: false }] }
  const delayed = step(null, relay, 2, { type: "manual", ...next.targets[2] })
  assert.equal(delayed.commands.length, 0)
  assert.equal(step(delayed.state, relay, 6.01, tick).commands[0].brightness, 255)
  const canceled = step(delayed.state, relay, 3, { ...off, transition: 0 })
  assert.equal(canceled.state.wake, null)
  assert.equal(step(canceled.state, relay, 6.01, tick).commands.length, 0)
})

test("steady-only members ignore effects and wake pulses, threshold works in both directions", () => {
  const relay = {
    ...lamp,
    members: [{ id: "relay", kind: "binary", on: false, mapping: { threshold: 60 } }],
  }
  const dark = step(null, relay, 0, scene).state
  assert.equal(dark.intent.scene, null)
  assert.deepEqual(step(dark, relay, 0, { type: "pulse", key: "bell", wake: true }).commands, [])
  const rising = step(dark, relay, 0, { ...on, transition: 10 })
  assert.equal(rising.state.wake, 6)
  const lit = step(rising.state, relay, 6.1, tick)
  assert.equal(lit.commands[0].brightness, 255)
  const falling = step(lit.state, relay, 10, { ...off, transition: 10 })
  assert.equal(falling.state.wake, 14)
  assert.equal(step(falling.state, relay, 14, tick).commands[0].brightness, 0)
})

test("retime only pending targets, deduplicate after clamping, forget failures and stale reports", () => {
  const edit = { ...on, color: 2300, transition: 10 }
  const first = step(null, lamp, 0, edit)
  assert.equal(first.commands[0].color, 2700)
  assert.deepEqual(step(first.state, lamp, 0, { ...edit, color: 2000 }).commands, [])
  const shortened = step(first.state, lamp, 1, { ...edit, transition: 2 })
  assert.equal(shortened.commands[0].duration, 2)
  const report = { type: "observe", reason: "report", id: "desk" }
  const echo = step(shortened.state, lamp, 2, report)
  assert.equal(echo.state.sent.length, 1)
  const landed = step(echo.state, lamp, 3, tick)
  assert.deepEqual(landed.commands, [])
  const stale = step(landed.state, lamp, 4, report)
  assert.equal(stale.state.sent.length, 0)
  const retry = step(stale.state, lamp, 4)
  assert.equal(retry.commands.length, 1)
  const failed = step(retry.state, lamp, 4, { type: "failed", ids: ["desk"] })
  assert.deepEqual(step(failed.state, lamp, 5).commands, retry.commands)
})

test("direct control yields one member until dashboard control, blackout always wins", () => {
  const pair = { ...lamp, members: [desk, { ...desk, id: "other" }] }
  const request = { type: "request", key: "pir", level: 0.2 }
  const start = step(null, pair, 0, request)
  const manual = step(start.state, pair, 1, { type: "observe", id: "other", reason: "direct" })
  const boost = step(manual.state, pair, 2, { ...request, level: 0.9 })
  assert.deepEqual(
    boost.commands.map((c) => c.id),
    ["desk"],
  )
  const blackoutPlan = step(boost.state, pair, 3, blackout)
  assert.deepEqual(
    blackoutPlan.commands.map((c) => c.brightness),
    [0, 0],
  )
  const lit = step(blackoutPlan.state, pair, 4, { type: "release", key: "sleep" })
  assert.deepEqual(
    lit.commands.map((c) => c.id),
    ["desk"],
  )
  const reset = step(lit.state, pair, 5, on)
  assert.equal(reset.commands.length, 2)
  const reconnected = step(reset.state, pair, 6, {
    type: "observe",
    id: "other",
    reason: "availability",
  })
  assert.deepEqual(
    reconnected.commands.map((c) => c.id),
    ["other"],
  )
})

test("solar changes respect channel limits, active deadlines and source loss", () => {
  const rising = {
    members: [desk],
    sun: [
      [0, 12],
      [1000, 15],
    ],
    defaultTransition: 0,
  }
  const a = step(null, rising, 0, on)
  assert.equal(a.state.wake, 0.05)
  const b = step(a.state, rising, 0.1, tick)
  assert.deepEqual(b.commands, [{ id: "desk", brightness: 255, color: 3862, duration: 60 }])
  const report = step(b.state, rising, 15, { type: "sun" })
  assert.deepEqual(report.commands, [])
  assert.equal(report.state.wake, 60.1)
  const lost = step(report.state, { ...rising, sun: null }, 20, { type: "sun" })
  assert.equal(lost.commands[0].color, 3850)
  assert.equal(lost.state.wake, null)
  const clamped = step(null, { ...rising, members: [{ ...desk, kelvin: [4000, 6500] }] }, 0, on)
  assert.equal(clamped.state.wake, null)
})

test("invalid boundaries, reserved keys and future cues fail without mutating state", () => {
  assert.throws(
    () =>
      track(
        0,
        [
          [0, 0],
          [1, 1],
        ],
        true,
      ),
    RangeError,
  )
  assert.throws(
    () =>
      track(0, [
        [0, 0],
        [0, 1],
      ]),
    RangeError,
  )
  assert.throws(() => step(null, { ...lamp, fadeLimit: 0 }, 0, on), RangeError)
  const state = step(null, lamp, 0, scene).state
  const before = JSON.stringify(state)
  for (const event of [
    { type: "release", key: "base" },
    { type: "request", key: "manual", level: 1 },
    { type: "request", key: "x", level: 1, ttl: Infinity },
    { type: "manual", transition: -1 },
    { type: "cues", key: "scene", cues: [{ at: 1, level: 1, duration: 1 }] },
  ])
    assert.throws(() => step(state, lamp, 0, event), RangeError)
  assert.equal(JSON.stringify(state), before)
})

test("resumed scenes wait for offline capabilities and never wake a fixed member", () => {
  const unknown = {
    ...lamp,
    members: [{ id: "desk", kind: "binary", available: false, on: false }],
  }
  const preferences = { lastLevel: 1, base: { level: 0 }, blackouts: [] }
  const waiting = step(null, unknown, 0, { type: "restore", preferences, defer: true, cues: [] })
  const restored = step(waiting.state, unknown, 0, { ...scene, key: "evening", resume: true })
  assert.equal(restored.state.intent.scene.key, "evening")
  assert.equal(restored.state.wake, null)
  assert.deepEqual(restored.commands, [])
  const back = step(restored.state, lamp, 10, {
    type: "observe",
    id: "desk",
    reason: "availability",
  })
  assert.equal(back.state.frame.owner, "evening")
  assert.equal(back.commands[0].brightness, 105)
})

test("queued manual fades keep their phase, expired queued leases cannot light a room", () => {
  const dark = step(null, lamp, 0).state
  const stale = step(dark, lamp, 10, { type: "request", key: "pir", level: 1, ttl: 3 }, { at: 5 })
  assert.equal(stale.state.brightness, 0)
  assert.equal(stale.state.wake, null)
  assert.ok(stale.commands.every((c) => c.brightness === 0))
  const manual = step(stale.state, lamp, 15, { ...on, transition: 10 }, { at: 12 })
  assert.equal(manual.state.frame.level, 0.3)
  assert.equal(manual.commands[0].duration, 7)
  assert.equal(manual.state.wake, 22)
  assert.throws(() => step(dark, lamp, 0, on, { at: 1 }), RangeError)
})
