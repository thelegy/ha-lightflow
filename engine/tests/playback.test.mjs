import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"
import { Playback } from "../animation/playback.ts"
import { processBatch } from "../host.ts"

const example = (name) =>
  readFileSync(new URL("../../animations/" + name + ".ts", import.meta.url), "utf8")
const request = (job) => JSON.parse(processBatch(JSON.stringify([job])))[0]
const start = { type: "start", run: "r", label: "demo", elapsed: 0, speed: 1, seed: 42 }

test("an unprintable exception does not abort sibling jobs", () => {
  const discover = (source) => ({ type: "discover", label: "demo.ts", source })
  const batch = [discover("throw Object.create(null)"), discover("")]
  assert.deepEqual(JSON.parse(processBatch(JSON.stringify(batch))), [
    { error: "Unknown engine error" },
    { ids: [] },
  ])
})

test("staggered lamps retain full fades at double speed after a partial release", () => {
  const wave = new Playback({
    ...start,
    source: example("ocean"),
    animation: "wave",
    counts: [1, 1, 1],
    speed: 2,
  })
  wave.detach(0)
  for (const index of [1, 2]) {
    const { cues } = wave.read({ index, start: 100 }, 104)
    assert.deepEqual(
      cues.map((c) => [c.at, c.duration]),
      [
        [100, 1],
        [101 + index / 4, 1.5],
        [102.5 + index / 4, 2.5],
      ],
    )
  }
})

test("concurrent sparkle generators keep independent random streams across refills", () => {
  const sparkle = (seed) =>
    new Playback({
      ...start,
      source: example("aurora"),
      animation: "sparkle",
      counts: Array(32).fill(1),
      seed,
    })
  const [a, b, replay] = [42, 99, 42].map(sparkle)
  const read = (run) =>
    Array.from({ length: 32 }, (_, index) => run.read({ index, start: 0 }, 15).cues)
  const expected = read(a)
  assert.equal(new Set(expected.map((c) => c[1].points.at(-1).L)).size, 2)
  assert.notDeepEqual(read(b), expected)
  assert.deepEqual(read(replay), expected)
})

test("forecast and retry reuse a single generator advance and keep curves inside the engine", () => {
  const source = `
    import {animation, fade, hold, hsb} from "lightflow/v1"
    animation({ id: "demo", name:"Demo", *run() {
      yield hold(35)
      console.log("advance")
      yield fade(hsb(120), 2)
    }})
  `
  assert.deepEqual(request({ ...start, source, animation: "demo", counts: [1] }), {})
  const job = {
    type: "step",
    lamp: { members: [{ id: "0", kind: "fade", on: false, chromatic: true }] },
    input: { base: { level: 0 }, last_level: 1 },
    chromatic: true,
    now: 10,
    state: null,
    event: {
      type: "scene",
      effect: "demo",
      transition: 0,
      playback: { run: "r", index: 0, start: 10 },
    },
  }
  job.state = request(job).state
  assert.equal(job.state.wake, 35) // Refill ten seconds before the hold ends.
  job.now = 45
  job.event = { type: "tick" }
  job.lamp.sun = 15
  const { forecast, logs } = request(job)
  assert.deepEqual(logs, [["demo", "info", 35, "advance"]])
  job.lamp.sun = forecast.map((t) => [t, 15])
  const plan = request(job)
  assert.ok(plan.commands.length)
  assert.equal(plan.state.playback.through, 35)
  assert.doesNotMatch(JSON.stringify(plan), /"points"|"cues"/)
  assert.deepEqual(request(job), plan)
})
