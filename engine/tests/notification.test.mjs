import assert from "node:assert/strict"
import test from "node:test"
import { estimate, step } from "@lightflow/engine"
import { at, interpolate } from "../animation/bernstein.ts"
import { black, hsb, kelvin } from "../animation/color.ts"
import { adjustColor } from "../color.ts"
import { round } from "../math.ts"
import { currentTarget } from "../native.ts"

const member = { id: "desk", kind: "fade", on: false, chromatic: true, kelvin: [2000, 6500] }
const lamp = { members: [member], circadian: false, defaultTransition: 0 }
const bell = { type: "pulse", key: "bell" }
const tick = { type: "tick" }
const manual = (level, color, transition = 0) => ({ type: "manual", level, color, transition })
const scene = (points, duration = 0) => ({
  type: "scene",
  effect: "test",
  cues: [{ at: 0, points, duration }],
})

function close(a, b) {
  assert.ok(Math.abs(a - b) < 1e-7, `${a} vs ${b}`)
}

// Deliver the same alarms the host sees, including short approximation legs.
function advance(state, until, rig = lamp) {
  for (let i = 0; state.wake !== null && state.wake < until; i++) {
    assert.ok(i < 50)
    const at = state.wake
    state = step(JSON.parse(JSON.stringify(state)), rig, at, tick).state
    assert.ok(state.wake === null || state.wake > at)
  }
  return state
}

test("a manual fade under the bell starts from the baseline and lands on the new blue", () => {
  const start = 123456.7
  const on = step(null, lamp, start - 1, manual(0.3, 2700))
  const ringing = step(on.state, lamp, start, bell)
  const before = advance(ringing.state, start + 1)
  const edit = step(before, lamp, start + 1, manual(0.6, [240, 100], 1))
  close(estimate(edit.state.intent, start + 1.5, "steady").level, 0.45)
  const last = advance(edit.state, start + 2)
  const [leg] = last.sent
  assert.ok(leg.at < start + 2)
  assert.deepEqual([leg.end, leg.brightness, leg.color], [start + 2, 153, [240, 100]])
  const done = step(last, lamp, start + 2, tick)
  assert.deepEqual(done.commands, [])
  assert.equal(done.state.wake, null)
})

test("a constant animation and the same steady light produce identical native pulse legs", () => {
  const blue = [240, 100]
  for (const [level, value] of [
    [0.6, hsb(240, 1, 0.6)],
    [0, black],
  ]) {
    const trace = (edit) => {
      const initial = step(null, lamp, 0, edit)
      let plan = step(initial.state, lamp, 1, { ...bell, wake: true })
      const commands = []
      while (plan.state.wake !== null) {
        commands.push(...plan.commands)
        assert.ok(commands.length < 20)
        plan = step(plan.state, lamp, plan.state.wake, tick)
      }
      assert.deepEqual(plan.commands, [])
      return commands
    }
    const steady = trace(manual(level, blue))
    assert.ok(steady.length >= 5)
    assert.deepEqual(steady, trace(scene([value])))
  }
})

test("the bell mixes independent scene and manual channels at the current phase", () => {
  const points = [hsb(15, 1, 0.1), hsb(90, 1, 0.8)]
  const playing = step(null, lamp, 0, scene(points, 5))
  for (const edit of [manual(0.42), manual(undefined, [210, 100])]) {
    const overridden = step(playing.state, lamp, 0.5, edit)
    const ringing = step(advance(overridden.state, 1), lamp, 1, bell)
    const base = estimate(overridden.state.intent, 1.8)
    const value = edit.color
      ? hsb(210, 1, base.level)
      : interpolate(
          black,
          base.sceneColor,
          Math.cbrt(0.42 / estimate(playing.state.intent, 1.8).level),
        )
    const expected = at([value, kelvin(2700)], 0.25)
    const actual = estimate(ringing.state.intent, 1.8).sceneColor
    for (const k of ["L", "a", "b"]) close(actual[k], expected[k])
    const last = advance(ringing.state, 3)
    const end = currentTarget(member, advance(overridden.state, 3).sent[0], 3)
    assert.equal(last.sent[0].end, 3)
    assert.equal(last.sent[0].brightness, round(end.brightness))
    assert.deepEqual(last.sent[0].color, end.color)
  }
})

test("a short motion lease expires during the final pulse leg", () => {
  const initial = step(null, lamp, 0, { type: "restore", base: { level: 0.4, color: 3654 } })
  const motion = step(initial.state, lamp, 0.5, {
    type: "request",
    key: "pir",
    level: 0.9,
    color: 5000,
    ttl: 2.25,
  })
  const ringing = step(motion.state, lamp, 1, bell)
  const due = advance(ringing.state, 2.75)
  assert.equal(due.wake, 2.75)
  const released = step(due, lamp, due.wake, tick)
  assert.equal(released.state.frame.owner, "bell")
  const last = advance(released.state, 3)
  // The ordinary half-second return is halfway through at pulse expiry.
  assert.deepEqual([last.sent[0].end, last.sent[0].brightness, last.sent[0].color], [3, 166, 4222])
  assert.deepEqual(step(last, lamp, 3, tick).commands, [
    { id: "desk", brightness: 102, color: 3654, duration: 0.25 },
  ])
})

test("the last leg keeps native xy, calibrated brightness and adjusted white exact", () => {
  for (const color of [4137, { x: 0.41, y: 0.36 }]) {
    const rig = {
      ...lamp,
      members: [{ ...member, xy: true, mapping: { maximum: 60 } }],
      dimToWarm: typeof color === "number",
    }
    const on = step(null, rig, 0, manual(0.5, color))
    const ringing = step(on.state, rig, 1, bell)
    const last = advance(ringing.state, 3, rig)
    const expected = rig.dimToWarm ? adjustColor(color, 1, 0.5) : color
    assert.deepEqual([last.sent[0].brightness, last.sent[0].color], [76, expected])
    assert.deepEqual(step(last, rig, 3, tick).commands, [])
  }
})

test("long manual fades keep their deadline through a pulse", () => {
  const on = step(null, lamp, 0, manual(0.3, 3000))
  const ringing = step(on.state, lamp, 1, bell)
  for (const [level, atExpiry] of [
    [0.3, 76],
    [0.9, 127], // One third of the actual native fade from 76 to 230.
  ]) {
    const edited = step(advance(ringing.state, 2), lamp, 2, manual(level, 6000, 3))
    const last = advance(edited.state, 3)
    const [leg] = last.sent
    assert.equal(leg.end, 3)
    close(leg.color, 3600) // One third of the reciprocal-temperature fade.
    assert.equal(leg.brightness, atExpiry)
    const next = step(last, lamp, 3, tick)
    assert.equal(next.commands[0].duration, 2)
    assert.equal(next.commands[0].color, 6000)
  }
})

test("canceling a pulse honors the return time or the explicit Off transition", () => {
  const rig = { ...lamp, joinTime: 0.7 }
  const quiet = { type: "inhibit", key: "quiet", sources: ["motion", "notification"] }
  for (const [initial, cancel, duration] of [
    [manual(0.5, 3000), { type: "release", key: "bell" }, 0.7],
    [scene([kelvin(3000)]), quiet, 0.7],
    [manual(0), manual(0, undefined, 1), 1],
  ]) {
    const base = step(null, rig, 0, initial)
    const ringing = step(base.state, rig, 1, { ...bell, wake: true })
    const peak = advance(ringing.state, 1.4, rig)
    const back = step(peak, rig, 1.4, cancel)
    assert.equal(back.commands[0].duration, duration)
    assert.equal(back.commands[0].brightness, base.state.sent[0].brightness)
    assert.equal(back.state.wake, null)
  }
})

test("muting and unmuting the bell leaves a native tint fade on schedule", () => {
  const warm = step(null, lamp, 0, manual(0.5, 3000))
  const cool = step(warm.state, lamp, 1, manual(0.5, 6000, 6))
  const ringing = step(cool.state, lamp, 2, bell)
  const muted = step(advance(ringing.state, 2.5), lamp, 2.5, {
    type: "inhibit",
    key: "quiet",
    sources: ["notification"],
  })
  assert.equal(muted.commands[0].duration, 0.5)
  const back = step(muted.state, lamp, 3, { type: "release", key: "quiet" })
  const last = advance(back.state, 4)
  assert.equal(last.sent[0].color, 4000)
  assert.equal(step(last, lamp, 4, tick).state.sent[0].end, 7)
})

test("the last leg meets an interrupted tint fade in each bulb's native coordinates", () => {
  const xy = { ...lamp, members: [{ ...member, xy: true }] }
  const red = step(null, xy, 0, manual(1, [0, 100]))
  const blue = step(red.state, xy, 1, manual(1, [200, 100], 10))
  const half = advance(step(blue.state, xy, 4, bell).state, 6, xy).sent[0].color
  close(half.x, 0.4225)
  close(half.y, 0.251)

  const white = { ...lamp, members: [{ ...member, chromatic: false }] }
  const warm = step(null, white, 0, scene([kelvin(3000)]))
  const cool = step(warm.state, white, 1, manual(undefined, 6000, 10))
  const ringing = step(cool.state, white, 4, bell)
  assert.equal(advance(ringing.state, 6, white).sent[0].color, 4000)
})

test("a tint edit during a pulse follows each bulb's uninterrupted native fade", () => {
  const bulb = { ...member, chromatic: false }
  const delayed = { ...bulb, id: "shelf", mapping: { start: 20 } }
  const white = { ...lamp, dimToWarm: true, members: [bulb] }
  const sky = step(null, white, 0, scene([kelvin(5000)]))
  const pair = { ...white, members: [bulb, delayed] }
  const rise = manual(1, 6000, 4)
  const tint = (level, color) => ({ ...manual(level, color, 4), changed: ["color"] })
  for (const [rig, initial, start, edit] of [
    [white, null, manual(0), rise],
    [white, null, manual(0.8), tint(0.8, 2500)],
    [white, sky.state, manual(0.3), tint(0.3, 6000)],
    [{ ...white, members: [delayed], fadeLimit: 2 }, null, manual(0), rise],
    [pair, null, manual(0), rise],
    [pair, null, manual(1, 2400), manual(0.1, 6000, 3)],
  ]) {
    const on = step(initial, rig, 1, start)
    const ringing = step(on.state, rig, 2, { ...bell, wake: true })
    const uninterrupted = advance(step(on.state, rig, 3, edit).state, 4, rig)
    const edited = step(advance(ringing.state, 3, rig), rig, 3, edit)
    const last = advance(edited.state, 4, rig)
    const resumed = step(last, rig, 4, tick)
    for (const [i, light] of rig.members.entries()) {
      const expected = uninterrupted.sent[i]
      assert.equal(last.sent[i].color, Math.round(currentTarget(light, expected, 4).color))
      close(resumed.state.sent[i].end, expected.end)
      assert.equal(resumed.state.sent[i].color, expected.color)
    }
  }
})

test("a brightness edit retimes the active white fade underneath the bell", () => {
  const moving = { ...scene([kelvin(3000), kelvin(3000, 0.6)], 10), lastLevel: 1 }
  for (const initial of [null, step(null, lamp, 0, moving).state]) {
    const warm = step(initial, lamp, 0.5, manual(0.5, 3000))
    const cool = step(advance(warm.state, 1), lamp, 1, manual(0.5, 6000, 6))
    const ringing = step(advance(cool.state, 2), lamp, 2, bell)
    const edited = step(advance(ringing.state, 3), lamp, 3, {
      ...manual(0.7, 6000, 2),
      changed: ["level"],
    })
    assert.equal(advance(edited.state, 4).sent[0].color, 4500)
  }
})

test("a pulse cannot rewind a color fade completed at the device limit", () => {
  const rig = { ...lamp, fadeLimit: 1 }
  const warm = step(null, rig, 0, manual(0.5, 3000))
  const cool = step(warm.state, rig, 1, manual(0.5, 6000, 10))
  assert.equal(cool.state.sent[0].end, 2)
  const ringing = step(cool.state, rig, 4, bell)
  const last = advance(ringing.state, 6, rig)
  assert.equal(last.sent[0].color, 6000)
  assert.deepEqual(step(last, rig, 6, tick).commands, [])
})

test("blackout masks even a waking pulse without restarting its clock", () => {
  const dark = step(null, lamp, 0, { type: "request", key: "quiet", source: "blackout", ttl: 1.8 })
  const ringing = step(dark.state, lamp, 1, { ...bell, wake: true })
  assert.equal(ringing.state.frame.owner, "quiet")
  assert.equal(ringing.state.wake, 1.8)
  const back = step(ringing.state, lamp, 1.8, tick)
  assert.equal(back.state.frame.owner, "bell")
  close(back.state.frame.level, 0.25 ** 3)
  const last = advance(back.state, 3)
  assert.equal(last.sent[0].brightness, 0)
  assert.equal(last.sent[0].end, 3)
})

test("a replacement scene enters from the running manual fade underneath the pulse", () => {
  const initial = step(null, lamp, 0, manual(0.2, [240, 100]))
  const fading = step(initial.state, lamp, 1, manual(0.8, [240, 100], 3))
  const ringing = step(fading.state, lamp, 1.6, bell)
  const edit = { ...scene([hsb(120)]), transition: 2 }
  const entry = step(advance(ringing.state, 2), lamp, 2, edit)
  const plain = step(fading.state, lamp, 2, edit)
  // At the first peak the baseline is 40% blue. The scene entry lasts
  // longer than the bell, so its original source is still visible at expiry.
  const expected = at([hsb(240, 1, 0.4), hsb(120)], 0.8)
  const last = advance(entry.state, 3.6)
  const actual = estimate(last.intent, 3.6).sceneColor
  for (const k of ["L", "a", "b"]) close(actual[k], expected[k])
  assert.equal(last.sent[0].end, 3.6)
  assert.deepEqual(
    last.sent[0].color,
    currentTarget(member, advance(plain.state, 3.6).sent[0], 3.6).color,
  )
})

test("motion ending with the pulse keeps the scene's ordinary return fade", () => {
  const playing = step(null, lamp, 0, scene([hsb(120, 1, 0.2)]))
  const motion = step(playing.state, lamp, 1, { type: "request", key: "pir", level: 0.9, ttl: 2 })
  const ringing = step(motion.state, lamp, 1, bell)
  const last = advance(ringing.state, 3)
  assert.equal(last.sent[0].brightness, 230)
  const plain = step(motion.state, lamp, 3, tick)
  assert.equal(plain.commands[0].duration, 0.5)
  assert.deepEqual(step(last, lamp, 3, tick).commands, plain.commands)
})

test("releasing blackout under a waking pulse uses the fade from dark", () => {
  const on = step(null, lamp, 0, manual(0.5, 3000))
  const dark = step(on.state, lamp, 0.1, { type: "request", source: "blackout", key: "night" })
  const edit = step(dark.state, lamp, 0.5, manual(0.8, 6000, 6))
  const ringing = step(edit.state, lamp, 1, { ...bell, wake: true })
  const release = { type: "release", key: "night" }
  const plain = advance(step(edit.state, lamp, 1.5, release).state, 3)
  const last = advance(step(ringing.state, lamp, 1.5, release).state, 3)
  assert.equal(last.sent[0].color, 6000)
  assert.deepEqual(currentTarget(member, last.sent[0], 3), currentTarget(member, plain.sent[0], 3))
  assert.equal(step(last, lamp, 3, tick).state.sent[0].end, plain.sent[0].end)
})

test("a white fade ending mid-pulse blends the same way as the settled white", () => {
  const rig = { ...lamp, dimToWarm: true, members: [{ ...member, chromatic: false }] }
  const on = step(null, rig, 0, manual(0.3, 5000))
  const ringing = step(on.state, rig, 1, bell)
  const edit = step(ringing.state, rig, 1.1, { ...manual(0.3, 2000, 0.7), changed: ["color"] })
  const first = advance(edit.state, 1.8, rig)
  const second = advance(first, 2.6, rig)
  // Both troughs have a 25% contribution from the same warm white.
  assert.equal(first.sent[0].color, 2265)
  assert.equal(second.sent[0].color, first.sent[0].color)
})
