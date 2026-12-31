import assert from "node:assert/strict"
import test from "node:test"
import { black, hsb, oklab } from "../animation/index.ts"
import { hueSaturation } from "../animation/color.ts"
import { colorAt } from "../animation/scene.ts"
import { estimate, preferences, step } from "@lightflow/engine"
import { boundaries, brightness, ramp } from "../layout.ts"
import { resolve, segment, winners } from "../timing.ts"

const scene = {
  key: "dusk",
  source: "scene",
  level: {
    start: 0,
    points: [
      [0, 0.2],
      [30, 0.8],
      [60, 0.2],
    ],
  },
}
const motion = { key: "hall", source: "motion", level: 0.9 }
const hue = { start: 0, duration: 10, points: [hsb(350, 0.5), hsb(10)] }

function plan(at, demands, knots = [], limit = 60) {
  const owners = winners(demands, at)
  return segment(at, owners, resolve(owners, at), knots, limit)
}

test("a held alert hides motion expiry, then returns to the current scene level", () => {
  const bell = { key: "bell", source: "notification", level: 1, color: 4500, until: 27 }
  const demands = [scene, { ...motion, until: 25 }, bell]
  assert.deepEqual(plan(24, demands, [], 1), { end: 27, color: 4500, level: 1 })
  const frame = resolve(winners(demands, 27), 27)
  assert.deepEqual(frame, resolve(winners([scene], 27), 27))
  assert.ok(Math.abs(frame.level - 0.74) < 1e-10)
  assert.equal(frame.wake, 30)
})

test("independent owners inherit wrapping hue until explicit white or off", () => {
  const tint = { key: "dusk", source: "scene", curve: hue }
  assert.deepEqual(plan(0, [tint, { ...motion, until: 5 }]), {
    end: 5,
    level: 0.9,
    color: hueSaturation(colorAt(hue, 5)),
  })
  const white = { key: "reading", source: "manual", color: 3200 }
  const frame = resolve(winners([{ ...scene, level: 0.4 }, white], 7), 7)
  assert.deepEqual([frame.level, frame.color, frame.wake], [0.4, 3200, null])
  assert.equal(resolve(winners([white], 7), 7).level, 0)
  const off = { ...motion, key: "quiet", level: 0 }
  const dark = resolve(winners([tint, motion, off], 5), 5)
  assert.deepEqual([dark.level, dark.owner, dark.animated, dark.wake], [0, "quiet", false, null])
})

test("a finite pulse targets its last point at the instant of expiry", () => {
  const level = {
    start: 1000,
    points: [
      [0, 0.5],
      [0.4, 1],
      [0.8, 0.5],
    ],
  }
  const demands = [scene, { key: "bell", source: "notification", level, until: 1000.8 }]
  const end = plan(plan(1000, demands).end, demands)
  assert.deepEqual([end.end, end.level], [1000.8, 0.5])
  assert.equal(resolve(winners(demands, end.end), end.end).owner, "dusk")
})

test("staggered thirds split both directions and independent caps preserve rounding", () => {
  const curves = [{ end: 100 / 3 }, { start: 100 / 3, end: 200 / 3 }, { start: 200 / 3 }].map(ramp)
  const knots = curves.flatMap(boundaries)
  const levels = (level) => curves.map((curve) => brightness(curve, level))
  assert.deepEqual(levels(0.5), [255, 128, 0])
  const first = plan(0, [scene], knots)
  const next = plan(first.end, [scene], knots)
  const falling = plan(30, [scene], knots)
  assert.ok(Math.abs(first.end - 20 / 3) < 1e-10)
  assert.deepEqual(levels(first.level), [255, 0, 0])
  assert.ok(Math.abs(next.end - 70 / 3) < 1e-10)
  assert.deepEqual(levels(next.level), [255, 255, 0])
  assert.ok(Math.abs(falling.end - 110 / 3) < 1e-10)
  assert.ok(Math.abs(falling.level - next.level) < 1e-10)
  const capped = ramp({ start: 20, end: 80, maximum: 60 })
  assert.deepEqual(
    [0.2, 0.5, 0.9].map((x) => [brightness(ramp(), x), brightness(capped, x)]),
    [
      [51, 0],
      [128, 76],
      [230, 153],
    ],
  )
})

const lamp = {
  members: [
    { id: "one", kind: "fade", on: true, brightness: 51 },
    { id: "two", kind: "dimmer", on: true, brightness: 51 },
  ],
  defaultTransition: 0,
}
const breathe = { type: "scene", effect: "breathe", cues: [] }

test("a steady fade during a pulse continues underneath a replacement scene", () => {
  const pulse = step(null, lamp, 0, { type: "pulse", key: "doorbell" }).state
  const edited = step(pulse, lamp, 0.4, { type: "manual", level: 1, transition: 10 }).state
  assert.equal(estimate(edited.intent, 0.4, "steady").level, 0.2)
  const playing = step(edited, lamp, 2, breathe).state
  assert.ok(Math.abs(estimate(playing.intent, 5.4, "steady").level - 0.6) < 1e-10)
})

test("held target survives motion, replacement and restored manual off until release", () => {
  let state = step(null, lamp, 0, { type: "manual", level: 0.3, color: [30, 80] }).state
  state = step(state, lamp, 1, breathe).state
  state = step(state, lamp, 2, { type: "request", key: "motion", level: 0.9, ttl: 5 }).state
  state = step(state, lamp, 3, { ...breathe, key: "evening" }).state
  assert.equal(estimate(state.intent, 3, "steady").level, 0.9)
  const held = estimate(state.intent, 7, "steady")
  assert.deepEqual([held.level, held.color], [0.3, [30, 80]])
  state = step(state, lamp, 8, { type: "manual", level: 0 }).state
  const { key, effect } = state.intent.scene
  const saved = JSON.parse(JSON.stringify(preferences(state.intent)))
  state = step(null, lamp, 0, { type: "restore", preferences: saved, defer: true }).state
  state = step(state, lamp, 0, { type: "scene", key, effect, resume: true, cues: [] }).state
  assert.equal(estimate(state.intent, 0, "steady").level, 0)
  state = step(state, lamp, 1, { type: "manual" }).state
  assert.deepEqual(estimate(state.intent, 1, "steady"), held)
  state = step(state, lamp, 2, { type: "release", key: "evening" }).state
  assert.equal(estimate(state.intent, 2, "steady").level, 0.2)
})

test("retarget a mapped script while a member is still on its dark plateau", () => {
  const first = step(null, lamp, 0, {
    type: "scene",
    key: "show",
    effect: "test/show",
    mapping: { start: 50 },
    cues: [{ at: 0, points: [black, oklab(1, 0, 0)], duration: 10 }],
  })
  assert.equal(estimate(first.state.intent, 7).level, 0)
  assert.equal(first.commands[0].brightness, 0)
  const again = step(first.state, lamp, 2, {
    type: "cues",
    key: "show",
    cues: [{ at: 2, points: [oklab(0.2, 0, 0), oklab(1, 0, 0)], duration: 4 }],
  })
  assert.equal(estimate(again.state.intent, 4.9).level, 0)
  assert.ok(estimate(again.state.intent, 5).level > 0)
  assert.equal(estimate(again.state.intent, 6).level, 1)
})
