import assert from "node:assert/strict"
import test from "node:test"
import {
  black,
  curve,
  enter,
  from,
  fade,
  hold,
  hsb,
  hsl,
  kelvin,
  lerp,
  loop,
  mix,
  oklab,
  play,
  repeat,
  rgb,
  schedule,
  sequence,
  xy,
} from "../animation/index.ts"
import { at, blend, split } from "../animation/bernstein.ts"
import { intensity, chromaticity } from "../animation/color.ts"
import { planCurve, redshift, target } from "../animation/render.ts"
import { colorAt } from "../animation/scene.ts"
import { asXY } from "../color.ts"
import { adjustments } from "../output.ts"
import { active } from "../requests.ts"
import { winners } from "../timing.ts"
import { estimate, step } from "@lightflow/engine"

const red = rgb(1, 0, 0),
  blue = rgb(0, 0, 1),
  white = oklab(1, 0, 0)
const lamp = { id: "a", kind: "fade", on: false, chromatic: true, xy: true }
const rig = { members: [lamp], circadian: false }
const almost = (a, b) => assert.ok(Math.abs(a - b) < 1e-7, `${a} vs ${b}`)
const scene = (points, duration = 4, at = 0) => ({
  type: "scene",
  effect: "aurora/sky",
  cues: [{ at, points, duration }],
})
const tick = { type: "tick" }

test("sRGB and HSL use gamma-encoded channels, HSB brightness is linear", () => {
  almost(intensity(rgb(0.5, 0.5, 0.5)), 0.21404114)
  assert.deepEqual(rgb(-1, 2, 0.5), rgb(0, 1, 0.5))
  assert.deepEqual(hsl(210, 0.5, 0.25), rgb(0.125, 0.25, 0.375))
  assert.deepEqual(hsl(30, 0.5, 0.75), rgb(0.875, 0.75, 0.625))
  for (const hue of [hsb, hsl]) {
    assert.deepEqual(hue(-120), blue)
    assert.deepEqual(hue(720, 1.1), red)
    assert.deepEqual(hue(210, -1), hue(210, 0))
  }
  assert.deepEqual(target(hsb(210, 0.8, 0.5), { ...lamp, xy: false }), {
    brightness: 128,
    color: [210, 80],
  })
})

test("dimming preserves wide-gamut xy and the white point", () => {
  const wide = xy(0.69, 0.3, 0.5)
  assert.deepEqual(target(wide, lamp), { brightness: 128, color: { x: 0.69, y: 0.3 } })
  const warm = kelvin(2400, 0.5)
  assert.deepEqual(chromaticity(warm), chromaticity(kelvin(2400)))
  const bulb = { ...lamp, xy: false, chromatic: false, kelvin: [2700, 6500] }
  assert.deepEqual(target(warm, bulb), { brightness: 128, color: 2700 })
  const cool = (hue) => target(hsb(hue, 0.9), bulb).color
  assert.ok(Math.abs(cool(207.4) - cool(207.5)) < 100)
  assert.equal(target(black, lamp).color, null)
})

test("invalid coordinates and non-finite inputs fail before playback", () => {
  assert.throws(() => xy(0.9, 0.2), /chromaticity/)
  assert.throws(() => xy(0.3, 0), /chromaticity/)
  assert.throws(() => kelvin(999), /1000/)
  assert.throws(() => rgb(NaN, 0, 0), /sRGB/)
  assert.throws(() => hsb(Infinity), /hue/)
  assert.throws(() => oklab(0, NaN, 0), /Oklab/)
  assert.throws(() => lerp(1, 2, NaN), /finite/)
})

test("lamp conversion clamps evaluated lightness, leaving curve controls intact", () => {
  const peak = oklab(3, 0.1, -0.2)
  const middle = colorAt({ start: 0, duration: 2, points: [black, peak, black] }, 1)
  assert.deepEqual(middle, { L: 1.5, a: 0.05, b: -0.1 })
  assert.deepEqual(target(middle, lamp), target(oklab(1, 0.05, -0.1), lamp))
  assert.deepEqual(target(oklab(-3, 0, 0), lamp), target(black, lamp))
})

test("redshift warms white without changing intensity or overflowing large controls", () => {
  const night = adjustments({ ...rig, circadian: true, sun: -10 }, 0)
  const high = oklab(Number.MAX_VALUE, Number.MAX_VALUE, -Number.MAX_VALUE)
  const shifted = redshift([black, white, blue, high], 4, night)
  assert.deepEqual(shifted[0], black)
  assert.ok(shifted[1].b > 0)
  almost(intensity(shifted[2]), intensity(blue))
  assert.ok(Object.values(target(shifted[3], lamp).color).every(Number.isFinite))
  almost(lerp(-Number.MAX_VALUE, Number.MAX_VALUE, 0.5), 0)
})

test("splitting a polynomial mix preserves the weighted value on both sides", () => {
  const a = [0.1, 0.8, 0.2],
    b = [1, 0.5],
    w = [0.2, 0.1, 0.4, 0.7]
  const [left, right] = split(blend(a, b, w), 0.3)
  for (const t of [0, 0.1, 0.3, 0.5, 0.9, 1]) {
    const expected = at(a, t) * (1 - at(w, t)) + at(b, t) * at(w, t)
    almost(t < 0.3 ? at(left, t / 0.3) : at(right, (t - 0.3) / 0.7), expected)
  }
})

test("mix clips each weight at its own crossings without clipping the input values", () => {
  assert.equal(lerp(-4, 8, -1), -4)
  assert.equal(lerp(-4, 8, 2), 8)
  const weight = from([-1, 2], fade([2, 0], 3))
  const frames = [...play(mix(black, white, weight), [1, 1])]
  assert.deepEqual(
    frames.map((f) => f.at),
    [0, 1, 1.5, 2],
  )
  for (const frame of frames) {
    const time = frame.at + frame.duration / 2
    const [a, b] = at(frame.points, 0.5)
    almost(a.L, Math.min(1, Math.max(0, time - 1)))
    almost(b.L, Math.min(1, 2 - (2 * time) / 3))
  }
})

test("mix clips an overshooting curve and leaves a tangent curve intact", () => {
  const pulse = (peak) => [...play(mix(black, white, from(0, curve([peak, 0], 1))), [1])]
  const tangent = pulse(2)
  assert.equal(tangent.length, 1)
  almost(at(tangent[0].points, 0.5)[0].L, 1)
  const [rise, top, fall] = pulse(3)
  assert.equal(top.at, 0.211325)
  assert.deepEqual(top.points, [[white]])
  assert.equal(fall.at, 0.788675)
  assert.deepEqual(rise.points.at(-1), [white])
  assert.deepEqual(fall.points[0], [white])
  assert.deepEqual(fall.points.at(-1), [black])
})

test("weight crossings within one clock tick keep the endpoints and the next fade's timing", () => {
  // The output saturates at 1, but the next fade starts from 4 and takes 3s to reach 1.
  const weight = from(-1, sequence(curve([5, -5, 4], 0.000001), fade(0, 4)))
  const frames = [...play(mix(black, white, weight), [1])]
  assert.deepEqual(
    frames.map((f) => f.duration),
    [0.000001, 3, 1],
  )
  assert.deepEqual(frames[0].points, [[black], [white]])
  assert.deepEqual(frames[2].points, [[white], [black]])
})

test("a zero hold preserves the previous endpoint and does not count as progress", () => {
  function* run() {
    const before = yield fade(red, 1)
    const after = yield hold(0)
    assert.deepEqual(after, before)
    yield fade(blue, 1)
  }
  const [first, next] = play(run, [1])
  assert.equal(first.duration, 1)
  assert.deepEqual(next, { at: 1, duration: 1, points: [[red], [blue]] })
  assert.throws(() => play(loop(hold(0)), [1]).next(), /did not advance/)
  assert.throws(() => play(loop(), [1]).next(), /did not advance/)
})

test("the runtime rejects invalid steps even when a collection skipped type checking", () => {
  assert.throws(() => fade(red, 0), /duration/)
  assert.throws(() => enter(blue, 0), /duration/)
  assert.throws(() => hold(-1), /duration/)
  const jump = { duration: 0, controls: [blue] }
  assert.throws(() => schedule([hold(0), jump], [1, 1]).next(), /duration/)
  assert.throws(() => curve([[red, blue], black], 3), /array of curves/)
  assert.throws(() => curve(Array(17).fill(blue), 1), /degree/)
  assert.throws(() => mix(red, 1, 0.5), /Mix inputs/)
  assert.throws(() => play([fade([red, blue], 1)], [1]).next(), /per-lamp/)
  assert.throws(() => play(sequence([]), [1]).next(), /Empty/)
  assert.throws(() => play([fade(1, 1)], [1]).next(), /Color/)
  assert.throws(() => play(async function* () {}, [1]).next(), /synchronous/)
})

test("mixed starts repeat each palette independently and resolve only selected lamps", () => {
  const colors = [red, blue]
  const a = from(colors, fade(white, 2))
  colors[0] = black
  const b = from(
    (i) => {
      assert.ok(i < 4, "read an unselected lamp")
      return i % 2 ? white : black
    },
    fade(red, 3),
  )
  const clip = mix(a, b, [0, 0.5, 1])
  const [entry, first, last] = play(enter(clip, 0.25), [1, 1, 1, 1])
  assert.deepEqual(entry.points.at(-1), [red, lerp(blue, white, 0.5), black, blue])
  assert.deepEqual(first.points[0], entry.points.at(-1))
  assert.deepEqual(last.points.at(-1), [white, lerp(white, red, 0.5), red, white])
})

test("per-lamp factories inherit their own color and the parent waits for the last one", () => {
  function* child() {
    const { count, lamps, time } = yield
    assert.equal(count, 1)
    assert.equal(lamps[0].index, 0)
    const end = yield fade(white, lamps[0].memberCount)
    assert.equal(end.time, time + lamps[0].memberCount)
  }
  function* group() {
    yield fade([red, white, blue], 2)
    const { time } = yield [child, fade(black, 1)]
    assert.equal(time, 6.5)
    yield fade(blue, 1)
  }
  const frames = [...play(group, [1, 2, 4], 0.5)]
  assert.deepEqual(frames[2].points[0], [white, black, lerp(blue, white, 0.25)])
  assert.deepEqual(frames[3].points[0], [white, black, white])
})

test("repeat delegates a fresh sequence each time and holds its final endpoint", () => {
  const pulse = sequence(fade(white, 1), fade(blue, 2))
  const frames = [...schedule(repeat(pulse, 2), [1])]
  assert.deepEqual(
    frames.map((f) => f.at),
    [0, 1e6, 3e6, 4e6, 6e6],
  )
  assert.deepEqual(frames[2].curves[0].points, [blue, white])
  assert.equal(frames.at(-1).until, Infinity)
  assert.deepEqual(frames.at(-1).curves[0].points, [blue])
})

test("a scalar mix yields one shared step even with a nested numeric weight", () => {
  const gain = mix(0, from(1, fade(0.5, 1)), 0.5)
  const tint = mix(black, white, gain)
  assert.deepEqual(tint.start, oklab(0.5, 0, 0))
  const run = tint.run()
  run.next()
  const lamps = [0, 1].map((index) => ({ index, memberCount: 1 }))
  const { value } = run.next({ time: 0, count: lamps.length, lamps })
  assert.deepEqual(value, fade(oklab(0.25, 0, 0), 1))
})

test("a final weight drops the unused branch and preserves the remaining curve", () => {
  const unused = from(blue, function* () {
    yield hold(2)
    throw Error("resumed a discarded branch")
  })
  const chosen = from(black, [curve([white, black], 4), fade(white, 1)])
  const clip = mix(unused, chosen, from(0, fade(1, 2)))
  const frames = [...schedule(sequence(enter(clip, 0.5), fade(red, 1)), [1, 1])]
  const tail = frames.find((f) => f.at === 2.5e6)
  const half = lerp(black, white, 0.5)
  assert.deepEqual(tail.curves[0].points, [half, half, black])
  assert.equal(tail.until, 4.5e6)
  const next = frames.find((f) => f.at === tail.until)
  assert.deepEqual(next.curves[1].points, [white, red])
})

test("a constant endpoint weight never starts the unused branch", () => {
  const unused = from(red, () => {
    throw Error("unused branch ran")
  })
  const chosen = from(blue, fade(white, 2))
  for (const clip of [
    mix(chosen, unused, 0),
    mix(unused, chosen, 1),
    mix(unused, chosen, [1, 2]),
  ]) {
    assert.deepEqual([...play(clip, [1, 2])], [...play(chosen, [1, 2])])
  }
})

test("a final selector lets a finished input end even when the discarded input loops", () => {
  const clip = mix(blue, from(red, loop(hold(1))), from(1, fade(0, 2)))
  const run = play(sequence(enter(clip, 1), fade(white, 1)), [1])
  for (let i = 0; i < 3; i++) run.next()
  assert.deepEqual(run.next().value.points, [[blue], [white]])
  assert.equal(run.next().done, true)
})

test("nested mixes preserve a long fade while the next lamp keeps cycling", () => {
  const lights = [fade(white, 10), loop(fade(white, 1), fade(black, 1))]
  const stream = schedule(mix(black, mix(black, from(black, lights), 0.8), 0.5), [1, 1])
  const first = stream.next().value.curves[0]
  assert.equal(first.end, 10e6)
  almost(first.points.at(-1).L, 0.4)
  for (let i = 1; i < 10; i++) {
    const { at, curves } = stream.next().value
    assert.equal(at, i * 1e6)
    assert.deepEqual(curves[0], first)
    almost(curves[1].points[0].L, i % 2 ? 0.4 : 0)
  }
})

test("a finished weight leaves the background intact until the group can resume", () => {
  const weights = from(0, sequence([hold(1), hold(2), hold(5)], fade(1, 1)))
  const clip = mix(from(black, fade(white, 10)), red, weights)
  const frames = [...schedule(clip, [1, 1, 1])]
  assert.deepEqual(
    frames.map((f) => f.at / 1e6),
    [0, 1, 2, 5, 6],
  )
  const held = frames[1].curves[0]
  assert.equal(held.end, 5e6)
  assert.deepEqual(frames[2].curves[0], held)
  assert.deepEqual(held.points.at(-1), lerp(black, white, 0.5))
  assert.deepEqual(frames[4].curves[0].points, [red])
})

test("a flare on one lamp rejoins the moving background at its current phase", () => {
  const times = []
  function* background() {
    const start = yield
    const end = yield fade(white, 10)
    times.push(start.time, end.time)
  }
  const flare = sequence(hold(3), fade([1, 0], 1), hold(1), fade(0, 1))
  const clip = mix(from(black, background), blue, from(0, flare))
  const pieces = [...play(clip, [1, 3], 0.5)]
  assert.deepEqual(times, [0.5, 10.5])
  assert.deepEqual(pieces[1].points.at(-1)[0], blue)
  almost(pieces[1].points.at(-1)[1].L, 0.4)
  for (const c of pieces[3].points.at(-1)) almost(c.L, 0.6)
  assert.deepEqual(pieces.at(-1).points.at(-1), [white, white])
})

test("a held branch keeps its own initial point, including across nested mixes", () => {
  const start = oklab(0.2, 0, 0)
  const pulse = mix(from(white, sequence(hold(1), fade(black, 1))), from(start, hold(2)), 0.5)
  const animation = sequence(fade(start, 1), enter(mix(pulse, from(start, hold(3)), 0.5), 1))
  const frames = [...play(animation, [1])]
  almost(frames[2].points[0][0].L, 0.4)
  almost(frames[4].points[0][0].L, 0.15)
})

test("a notification blends with a moving curve and rejoins exactly", () => {
  const bg = { start: 0, duration: 12, points: [blue, red, white] }
  const first = step(null, rig, 0, { ...scene(bg.points, 12), transition: 0 })
  const { intent } = step(first.state, rig, 5, { type: "pulse", key: "bell" }).state
  for (const [t, weight] of [
    [5, 0],
    [5.2, 0.5],
    [5.4, 1],
    [5.8, 0.25],
    [6.8, 0.125],
    [7, 0],
  ]) {
    const expected = at([colorAt(bg, t), kelvin(2700)], weight)
    const actual = estimate(intent, t).sceneColor
    for (const channel of ["L", "a", "b"]) almost(actual[channel], expected[channel])
  }
})

test("curved hardware dispatch respects deadlines, minimum spacing and late ticks", () => {
  const limited = { ...rig, joinTime: 5, fadeLimit: 0.5 }
  const first = step(null, limited, 0, scene([red, blue]))
  const end = first.state.wake
  assert.ok(end > 0 && end <= limited.fadeLimit)
  assert.equal(first.commands[0].duration, end)
  assert.deepEqual(first.commands[0].color, chromaticity(at([red, blue], end / 4)))
  let p = first
  let previous = 0
  let sent = 1
  while (p.state.wake !== null) {
    const t = p.state.wake
    assert.ok(t > previous && t <= 4)
    p = step(structuredClone(p.state), limited, t, tick)
    if (p.commands.length) {
      assert.ok(t - previous >= 0.05 - 1e-10)
      previous = t
      sent++
    }
    assert.ok(sent < 30)
  }
  assert.deepEqual(p.state.sent[0].color, chromaticity(blue))
  const late = step(first.state, limited, 7, tick)
  assert.deepEqual(late.commands[0].color, chromaticity(blue))
  assert.equal(late.state.wake, null)
})

test("a slightly late stitched cue avoids a spurious jump and an explicit cut gets a gap", () => {
  const initial = step(null, rig, 0, scene([black, blue]))
  const next = step(initial.state, rig, 4.004, {
    type: "cues",
    key: "scene",
    cues: [{ at: 4, points: [blue, red], duration: 2 }],
  })
  assert.equal(next.commands.length, 1)
  assert.ok(next.commands[0].duration > 0)
  const cut = step(next.state, rig, 4.02, {
    type: "cues",
    key: "scene",
    cues: [{ at: 4.02, points: [white, blue], duration: 1 }],
  })
  assert.equal(cut.commands.length, 0)
  almost(cut.state.wake, 4.054)
  const start = step(cut.state, rig, cut.state.wake, tick)
  assert.equal(start.commands[0].duration, 0)
  almost(start.state.wake, 4.104)
  const moving = step(start.state, rig, start.state.wake, tick)
  assert.ok(moving.commands[0].duration > 0)
})

test("stopping reveals the input and a finished curve holds its target", () => {
  const p = step(null, rig, 0, scene([black, white], 10))
  const stopped = step(p.state, rig, 5, { type: "manual", stopScene: true })
  assert.equal(stopped.state.frame.level, 0)
  const last = step(p.state, rig, 12, tick)
  assert.equal(last.state.frame.level, 1)
  assert.equal(last.state.wake, null)
})

test("the renderer budgets one command for a short fade but two for a round trip", () => {
  const c = { start: 0, duration: 0.3, points: [blue, red, white] }
  const owner = { key: "scene", source: "scene", curve: c }
  const plan = planCurve(
    { level: owner, color: owner },
    0,
    60,
    adjustments(rig, 0),
    lamp,
    target(blue, lamp),
  )
  almost(plan.seconds, 0.3)
  assert.deepEqual(plan.to, target(white, lamp))

  // A color-only override must leave both legs of a brightness pulse intact.
  const room = {
    members: [{ id: "white", kind: "fade", on: false, kelvin: [2000, 6500] }],
    circadian: false,
  }
  const motion = { type: "request", key: "motion", ttl: 3 }
  const tint = step(null, room, 0, { ...motion, color: 3200 })
  const start = step(tint.state, room, 1, {
    ...scene([black, white, black], 0.3, 1),
    transition: 0,
  })
  assert.equal(start.commands[0].brightness, 32)
  assert.equal(start.commands[0].color, 3200)
  almost(start.commands[0].duration, 0.15)
  const back = step(start.state, room, start.state.wake, tick)
  assert.equal(back.commands[0].brightness, 0)
  almost(back.commands[0].duration, 0.15)
  assert.equal(step(back.state, room, back.state.wake, tick).state.wake, 3)

  // A manual fade crosses the lamp's 50% threshold halfway through, with tint still moving.
  const mapped = { ...room, members: [{ ...room.members[0], mapping: { start: 50 } }] }
  const sky = step(null, mapped, 0, scene([kelvin(2700), kelvin(6000)]))
  const dim = step(sky.state, mapped, 0.2, { ...motion, level: 0.2 })
  const rise = step(dim.state, mapped, 1, { type: "manual", level: 0.8, transition: 0.3 })
  assert.equal(rise.state.sent[0].brightness, 0)
  almost(rise.state.wake, 1.15)
  const [cmd] = step(rise.state, mapped, rise.state.wake, tick).commands
  almost(cmd.duration, 0.15)
  assert.equal(cmd.brightness, 153)
  assert.ok(cmd.color > 2700)
})

test("entry blends from an in-flight fade through the last held color unless explicitly instant", () => {
  const dimmer = { ...rig, members: [{ id: "a", kind: "fade", on: false }] }
  const rise = step(null, dimmer, 0, { type: "manual", level: 1, transition: 10 })
  const clip = scene([white, black], 0.3, 1)
  const entry = step(rise.state, dimmer, 1, clip)
  const light = (t) => estimate(entry.state.intent, t).level
  almost(light(1), 0.1)
  almost(light(1.3), 0.1 * 0.7 ** 3)
  almost(light(1.5), 0.1 * 0.5 ** 3)
  assert.equal(light(2), 0)
  const flash = step(rise.state, dimmer, 1, { ...clip, transition: 0 })
  assert.deepEqual(flash.commands, [{ id: "a", brightness: 255, color: null, duration: 0 }])
  const down = step(flash.state, dimmer, flash.state.wake, tick)
  assert.equal(down.commands[0].brightness, 0)
  almost(down.state.wake, 1.3)
})

test("entering a scene at the same brightness stays steady even on a narrow ramp", () => {
  const room = { ...rig, members: [{ id: "a", kind: "fade", on: false }] }
  const level = 127 / 255
  const manual = step(null, room, 0, { type: "manual", level, transition: 0 })
  const color = oklab(Math.cbrt(0.99 + 0.01 * level), 0, 0)
  const entry = step(manual.state, room, 1, { ...scene([color], 5, 1), mapping: { start: 99 } })
  assert.deepEqual(entry.commands, [])
})

test("composite calibration follows the entry mix and notification", () => {
  const room = { ...rig, members: [{ ...lamp, on: true, brightness: 255, color: [0, 0] }] }
  const clip = { ...scene([black, white], 1), mapping: { start: 50, maximum: 40 } }
  const first = step(null, room, 0, clip)
  const [cmd] = first.commands
  const t = cmd.duration
  // The incoming gain is t, its weight is t, and the outgoing gain is 1.
  const mixed = (1 - t + t * t) ** 3
  assert.equal(cmd.brightness, Math.round(102 * Math.max(0, 2 * mixed - 1)))
  const bell = step(first.state, room, 0.1, { type: "pulse", key: "bell" })
  almost(estimate(bell.state.intent, 0.5).level, 0.4)
  const peak = step(bell.state, room, bell.state.wake, tick)
  assert.equal(peak.commands[0].brightness, 102)

  const override = step(first.state, room, 1, { type: "manual", color: [120, 100], transition: 0 })
  const ringing = step(override.state, room, 2, { type: "pulse", key: "bell" })
  almost(estimate(ringing.state.intent, 2.4).level, 0.4)

  const high = oklab(1.5, 0.1, -0.2)
  const mapped = step(null, rig, 0, { ...scene([high]), transition: 0, mapping: { maximum: 50 } })
  const { intent } = step(mapped.state, rig, 1, { type: "pulse", key: "bell" }).state
  const output = planCurve(
    winners(active(intent, 1), 1),
    1,
    0.4,
    adjustments(rig, 1),
    lamp,
    target(white, lamp),
  )
  assert.deepEqual(output.from, { brightness: 128, color: chromaticity(high) })
})

test("returning to a curve during the command gap keeps the original join deadline", () => {
  const bg = step(null, rig, 0, { ...scene([black, white], 2), transition: 0 })
  const blocked = step(bg.state, rig, 1, { type: "request", source: "blackout", key: "dark" })
  const back = step(blocked.state, rig, 1.01, { type: "release", key: "dark" })
  assert.deepEqual(back.commands, [])
  almost(back.state.wake, 1.05)
  const refresh = step(back.state, rig, 1.02, { type: "curves" })
  const joined = step(JSON.parse(JSON.stringify(refresh.state)), rig, refresh.state.wake, tick)
  almost(joined.commands[0].duration, 0.46)
  almost(joined.state.wake, 1.51)
  assert.equal(joined.commands[0].brightness, Math.round(255 * (1.51 / 2) ** 3))
})

test("manual tint reaches its deadline across a scene's shorter brightness fades", () => {
  const room = { ...rig, members: [{ id: "desk", kind: "fade", on: false, kelvin: [2000, 6500] }] }
  const bg = step(null, room, 0, { ...scene([black, white], 2), transition: 0 })
  let plan = step(bg.state, room, 0.6, { type: "manual", color: 3000, transition: 1 })
  assert.ok(plan.commands[0].color > 3000)
  for (let i = 0; i < 6 && plan.state.wake < 1.6; i++)
    plan = step(plan.state, room, plan.state.wake, tick)
  almost(plan.state.wake, 1.6)
  assert.equal(plan.commands[0].color, 3000)
  assert.equal(plan.commands[0].brightness, Math.round(255 * 0.8 ** 3))

  // With adaptive lighting, a repeated manual primary stays pure as the scene brightens.
  const adaptive = { members: [{ ...lamp, kelvin: [2700, 6500] }] }
  const green = { type: "manual", color: [120, 100], transition: 0 }
  const rising = step(null, adaptive, 0, { ...scene([black, white], 2), transition: 0 })
  const set = step(rising.state, adaptive, 0.4, green)
  const repeated = step(set.state, adaptive, 0.6, { ...green, transition: 1 })
  assert.deepEqual(repeated.commands[0].color, asXY(green.color))

  // A cue boundary 100 ms into a fade from red to warm white still needs color.
  const held = step(null, adaptive, 0, { ...scene([red], 1), transition: 0 })
  const warm = step(held.state, adaptive, 0.9, { type: "manual", color: 2700, transition: 1 })
  assert.ok(warm.commands[0].color.x > 0.6)
  const finish = step(warm.state, adaptive, 1, tick)
  assert.equal(finish.commands[0].color, 2700)
  almost(finish.commands[0].duration, 0.9)

  // All three whites hit the lamp's 2700 K floor. Retargeting must not flash orange.
  const night = { ...adaptive, sun: -10 }
  const dim = step(null, night, 0, { ...scene([oklab(0.5, 0, 0)], 1), transition: 0 })
  const initial = step(dim.state, night, 0.1, { type: "manual", color: 4000, transition: 0 })
  const warming = step(initial.state, night, 0.3, { type: "manual", color: 3500, transition: 1 })
  const changed = step(warming.state, night, 0.9, { type: "manual", color: 3000, transition: 1 })
  assert.deepEqual(changed.commands, [])
})

test("interrupting a manual hue fade on an xy lamp uses the midpoint in xy", () => {
  const manual = { type: "manual", level: 1, color: [0, 100], transition: 0 }
  const start = step(null, rig, 0, manual)
  const fade = step(start.state, rig, 1, { ...manual, color: [200, 100], transition: 10 })
  const entry = step(fade.state, rig, 6, { ...scene([red], 20, 6), transition: 1 })
  const { x, y } = entry.state.sent[0].from.color
  // Home Assistant sends (0.701, 0.299) and (0.144, 0.203) to an xy-only lamp.
  almost(x, 0.4225)
  almost(y, 0.251)
})

test("retarget a split chromatic fade from the last native command, including mid-flight", () => {
  const room = { members: [{ ...lamp, kelvin: [2700, 6500] }], sun: -10, fadeLimit: 0.5 }
  const start = step(null, room, 0, { ...scene([red], 30), transition: 0 })
  const edit = { type: "manual", color: 2700, transition: 10 }
  let p = step(start.state, room, 1, edit)
  for (let t = 1.5; t <= 6; t += 0.5) p = step(p.state, room, t, tick)
  const { from, color } = p.state.sent[0]
  const halfway = (from.color.x + color.x) / 2
  const again = step(JSON.parse(JSON.stringify(p.state)), room, 6.25, edit)
  almost(again.state.sent[0].from.color.x, halfway)
  assert.ok(again.commands[0].color.x < halfway)
  assert.ok(again.commands[0].color.x > chromaticity(kelvin(2700)).x)
})
