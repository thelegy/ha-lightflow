import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import { createRequire } from "node:module"
import { fileURLToPath } from "node:url"
import { adjustColor, asXY, evaluate } from "../color.ts"
import { step } from "../index.ts"
import { sample, track } from "../timing.ts"

const frontend = createRequire(new URL("../../frontend/package.json", import.meta.url))
const { buildSync } = frontend("esbuild")
const { QuickJS } = await import(frontend.resolve("quickjs-wasi"))

const reference = JSON.parse(
  execFileSync(
    "uv",
    ["run", "--quiet", "--managed-python", "python", "-m", "engine.tests.reference"],
    { cwd: new URL("../../", import.meta.url), encoding: "utf8" },
  ),
)

function compare(actual, expected, path) {
  if (typeof expected === "number") {
    assert.ok(
      typeof actual === "number" && Math.abs(actual - expected) < 1e-8,
      `${path}: ${actual} != ${expected}`,
    )
  } else if (expected !== null && typeof expected === "object") {
    assert.deepEqual(Object.keys(actual).sort(), Object.keys(expected).sort(), path)
    for (const [k, v] of Object.entries(expected)) compare(actual[k], v, `${path}.${k}`)
  } else {
    assert.equal(actual, expected, path)
  }
}

function replay(run, [lamp, events, expected]) {
  let state = null
  for (const [i, [now, event]] of events.entries()) {
    const input = JSON.stringify([state, lamp, event])
    const plan = run(state, lamp, now, event)
    assert.equal(JSON.stringify([state, lamp, event]), input, "mutated input")
    state = JSON.parse(JSON.stringify(plan.state))
    const { frame, brightness, wake, followingSun } = state
    const commands = [...plan.commands].sort((a, b) => (a.id < b.id ? -1 : 1))
    compare(
      { frame, brightness, wake, followingSun, commands },
      expected[i],
      `t=${now} ${event.type}`,
    )
  }
}

for (const [name, trace] of Object.entries(reference.traces)) {
  test(`Python controller parity — ${name}`, () => replay(step, trace))
}

test("Python color conversions and cubic curves", () => {
  for (const [base, d, b, expected] of reference.shifts) {
    compare(adjustColor(base, d, b), expected, JSON.stringify([base, d, b]))
  }
  for (const [color, expected] of reference.xy) assert.deepEqual(asXY(color), expected)
  reference.samples.forEach((v, i) => compare(evaluate(reference.curve, i / 100), v, String(i)))
})

test("bundled engine in a fresh QuickJS VM matches the same Python traces", async () => {
  const bundle = buildSync({
    entryPoints: [fileURLToPath(new URL("../index.ts", import.meta.url))],
    platform: "neutral",
    format: "iife",
    globalName: "engine",
    target: "es2022",
    bundle: true,
    write: false,
  }).outputFiles[0].text
  const wasm = readFileSync(
    new URL("../../custom_components/lightflow/animations/quickjs.wasm", import.meta.url),
  )
  using vm = await QuickJS.create({ wasm })
  vm.evalCode("delete globalThis.Date; delete globalThis.performance; " + bundle).dispose()
  const run = (...args) => {
    using result = vm.evalCode(`JSON.stringify(engine.step(...${JSON.stringify(args)}))`)
    return JSON.parse(result.toString())
  }
  for (const trace of Object.values(reference.traces)) replay(run, trace)
})

test("finite and looping tracks including negative phase and fractional boundaries", () => {
  for (const [data, at, expected, wake] of reference.tracks) {
    const [value, next] = sample(track(data.start, data.points, data.loop), at)
    compare(value, expected, String(at))
    compare(Number.isFinite(next) ? next : null, wake, String(at))
  }
})
