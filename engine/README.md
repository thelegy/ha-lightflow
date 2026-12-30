# Lightflow engine

[Public types and functions](index.ts) · [Events and state](controller.ts) · [Inputs and commands](output.ts)

```ts
import { step, estimate, type Lamp, type Plan } from "./index.ts"

const lamp: Lamp = {
  members: [{ id: "desk", kind: "fade", on: false, kelvin: [2200, 6500] }],
  sun: [[0, 12], [600, 13.8]],
}
const observed = step(null, lamp, 0) // passive adoption
const plan: Plan = step(observed.state, lamp, 10, {
  type: "manual", level: 0.8, transition: 4,
})
const halfway = estimate(plan.state.intent, 12) // logical level 0.4
const next = step(plan.state, lamp, 14, { type: "tick" })
```

One state per wrapper or legacy multi-output lamp. Pass a complete, validated snapshot and monotonic seconds on each call. Treat inputs and returned state as immutable. State survives a JSON round trip. Omit unspecified fields. Levels are 0–1, hardware brightness is 0–255, mappings use percent, and color is kelvin, `[degrees, percent]` or `{x, y}`. A member's `kelvin` range enables temperature and `chromatic` enables HA color conversion. Set `xy` to prefer direct CIE xy commands for animation curves.

- Dispatch `commands` once. Zero brightness means off. Serialize updates per lamp and pass unsuccessful member IDs in the next step’s options, e.g. `step(state, lamp, now, event, { failed: ["desk"] })`. `observe` distinguishes device reports, direct user control and availability changes.
- Replace the lamp timer with `state.wake` (absolute seconds, `null` for idle). Deliver `tick` at or after that deadline. `state.frame` holds unadjusted winners and their own boundary. `state.brightness` reports a manual destination throughout its fade.
- Start a `scene` with its first due cues. Omit the key for dashboard selection. Its optional `transition` blends the current light into the running scene over that many seconds (otherwise `defaultTransition`, initially 1). Zero applies the opening color immediately. A restored scene uses `joinTime`. Feed subsequent `cues` for that key in timestamp order, batching missed cues before a simultaneous tick. The host schedules future cues, discards superseded runs even if keys repeat, and can set `keepManual` for edits during startup.
- `estimate` evaluates the logical requests at a given time. The renderer separately estimates each member's physical output from the most recent transition in `state.sent`. An animation cue has the shape `{ at, duration, points }`. Its first Oklab control gives the explicit start, independently of any lamp state. A scene can provide a composite `mapping` that applies to the final mixed brightness, including notifications.
- For dashboard groups, call `mapComposite({ mappings, now, from, to, duration, previous })`. Forward the returned hardware brightness and switch deadlines in mapping order. Reuse its ramp only while every wrapper still follows that command.
- Supply `sun` as elevation in degrees or ordered forecasts in the same clock. Samples interpolate linearly and hold at the ends. Missing sun uses half daylight. Send `sun` on reports and `curves` when selected Bézier segments change.

## Home Assistant host

[host.ts](host.ts) is the private entry point of the [packaged bundle](../custom_components/lightflow/engine.js). The portable [engine](index.ts) and the isolated [animation SDK](animation/sdk.ts) share color and Bernstein math. Only the SDK executes user generators.

| Engine source | Responsibility |
| --- | --- |
| [requests](requests.ts) | Requests, masks, manual edits, held targets, due cues and durable preferences |
| [timing](timing.ts), [layout](layout.ts) | Arbitration, tracks, native segments, calibration, group ramps and switch crossings |
| [color](color.ts), [output](output.ts) | Color interpolation, daylight, dimming, response curves and device adaptation |
| [native](native.ts) | Estimating interrupted transitions and checking candidate hardware fades |
| [animation](animation/index.ts), [render](animation/render.ts) | Virtual time, curve composition, white point adjustment and native transitions |
| [controller](controller.ts) | Adoption, observations, command history, deadlines and logical brightness |
| [host](host.ts) | Batched steps, group edits, published color mode and restore data |

[The HA controller](../custom_components/lightflow/controller.py) sends whitelisted observations and settings. A queued step can supply an earlier edit time with `at` so delays count towards leases and fades. With a solar reading the host first collects the times sampled by the step using the optional `forecast` set. Those times depend on the requested tracks and hardware limits. HA calculates the exact elevations off the event loop and supplies them as ordered samples for the committed step. A missing reading needs one pass.

The host keeps the serialized snapshot in memory and schedules the returned alarm. `preferences(state.intent)` returns the durable lamp settings. Home Assistant adds the key, effect and start time for animations it can resume. To resume one, send `restore` with `defer: true`, then send `scene` with `resume: true` and the first due cues. A restore without a scene can publish immediately. Python owns selection and cancellation of runs, future cue timers, HA dispatch and Zigbee routing. See the [runtime architecture](../ARCHITECTURE.md) for VM lifetimes and restoration.

## Checks

From the repository root with Node 24 and uv, run `npm ci --prefix frontend` once, then

```sh
frontend/node_modules/.bin/tsc -p engine
frontend/node_modules/.bin/oxlint --deny-warnings engine
npm run runtime --prefix frontend
node --test engine/tests/*.test.mjs
./test
```

Node tests the portable source, including timing boundaries and selected color values from the original Python engine. The HA suite runs the installed QuickJS bundle through Wasmtime with simulated lights and switches. Physical interpolation, cancellation and latency depend on the device.

## Inspect a v1 animation locally

Run this from the repository root with Node 24. Each item contains virtual seconds and an ordered array of control points. Every control holds one color per selected wrapper. The three entries in `[1, 1, 1]` describe three wrappers with one physical member each.

```sh
node --input-type=module <<'JS'
import { play, fade, rgb, sequence } from "./engine/animation/index.ts"
const pair = [rgb(12 / 255, 50 / 255, 90 / 255), rgb(0, 100 / 255, 40 / 255)]
const run = sequence(fade(pair, 1), fade(pair.toReversed(), 4))
console.dir([...play(run, [1, 1, 1])], {depth: null})
JS
```

The inspector aligns curves at each deadline. The worker dispatches each original transition once, even when other lamps have shorter curves.

The [collection examples](../animations/aurora.ts) use the same evaluator inside QuickJS. Rebuild the guest and trusted bundles together with `npm run runtime --prefix frontend`.
