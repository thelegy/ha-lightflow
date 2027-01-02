# Lightflow engine

[Public types and functions](index.ts) · [Events and state](controller.ts) · [Inputs and commands](output.ts)

```ts
import { step, estimate, type Lamp, type Plan } from "@lightflow/engine"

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
- Replace the lamp timer with `state.wake` (absolute seconds, `null` for idle). Deliver `tick` at or after that deadline. `state.frame` holds unadjusted winners and their own boundary. The host supplies a complete manual destination on each input edit. Use `changed` to identify edited channels during playback, and `stopScene: true` alone to remove the overlay. To power off and cancel playback, send `stopScene: true` with `level: 0`.
- Start a `scene` with its first due cues. Pass `lastLevel` to scale the cues by the steady brightness, using that remembered level when the lamp is off. A slider edit updates the steady target without interrupting the animation clock. For a combined brightness and effect selection, supply the updated `manual` target with the scene. Omit the key for dashboard selection. Its optional `transition` blends the current light into the running scene over that many seconds (otherwise `defaultTransition`, initially 1). Zero applies the opening color immediately. A restored scene uses `joinTime`. Feed subsequent `cues` for that key in timestamp order, batching missed cues before a simultaneous tick. The host schedules future cues, discards superseded runs even if keys repeat, and can set `keepManual` for edits during startup.
- `estimate` evaluates the logical requests at a given time. The renderer separately estimates each member's physical output from the most recent transition in `state.sent`. An animation cue has the shape `{ at, duration, points }`. Its first Oklab control gives the explicit start, independently of any lamp state. A scene can provide a composite `mapping` that applies to the final mixed brightness, including notifications.
- For dashboard groups, call `mapComposite({ mappings, now, from, to, duration, previous })`. Forward the returned hardware brightness and switch deadlines in mapping order. Reuse its ramp only while every wrapper still follows that command.
- Supply `sun` as elevation in degrees or ordered forecasts in the same clock. Samples interpolate linearly and hold at the ends. Missing sun uses half daylight. Send `sun` on reports and `curves` when selected Bézier segments change.

## Home Assistant host

[host.ts](host.ts) is the private entry point of the [packaged bundle](../custom_components/lightflow/dist/engine.js). The planner and [animation SDK](animation/sdk.ts) run in the same QuickJS instance. Home Assistant and the browser simulator use the same bundle.

| Engine source | Responsibility |
| --- | --- |
| [requests](requests.ts) | Requests, masks, manual transition tracks, scene overrides and due cues |
| [timing](timing.ts), [layout](layout.ts) | Arbitration, tracks, native segments, calibration, group ramps and switch crossings |
| [color](color.ts), [output](output.ts) | Color interpolation, daylight, dimming, response curves and device adaptation |
| [native](native.ts) | Estimating interrupted transitions and checking candidate hardware fades |
| [animation](animation/index.ts), [render](animation/render.ts) | Virtual time, curve composition, white point adjustment and native transitions |
| [controller](controller.ts) | Adoption, observations, command history, deadlines and rendered frames |
| [playback](animation/playback.ts) | Shared generator, per-lamp cue queues and refill deadlines |
| [host](host.ts) | Batched steps, group edits, control projection and input binding |

[The HA controller](../custom_components/lightflow/controller.py) sends whitelisted observations and settings. A queued step can supply an earlier edit time with `at` so delays count towards leases and fades. With a solar reading the host first collects the times sampled by the step using the optional `forecast` set. Those times depend on the requested tracks and hardware limits. HA calculates the exact elevations off the event loop and supplies them as ordered samples for the committed step. A missing reading needs one pass.

[Python](../custom_components/lightflow/controls.py) owns the adopted baseline, manual selection and remembered brightness. It sends this input with each job. The engine converts edits into timed demands and reports adoption from calibrated observations. The dashboard projection excludes scene and notification curves. The host keeps the serialized runtime snapshot in memory, schedules the returned alarm and saves its own input alongside untimed blackouts and resumable scene metadata. To resume one, send `restore` with the baseline, manual target, blackouts, saved channel overrides and `defer: true`. Edits during startup update those overrides. A restore without a scene can publish immediately.

For collections the host sends `start` with the source and ordered member counts, then a `scene` event per lamp with the run ID, index and common start time. A restored preset also sets `resume: true`. The engine supplies the cues to `step` internally, combines their deadlines with `state.wake` and keeps the curves in memory until the host acknowledges its new position. Python handles selection, cancellation, HA dispatch and Zigbee routing. See the [runtime architecture](../ARCHITECTURE.md) for VM lifetimes and restoration.

## Checks

From the repository root with Node 24, uv and [reviewdog](https://github.com/reviewdog/reviewdog#installation), run `npm ci` once, then

```sh
npm run typecheck
npm run lint:pr
npm run build:runtime
npm test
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

The inspector aligns curves at each deadline. Playback dispatches each original transition once, even when other lamps have shorter curves.

The [collection examples](../animations/aurora.ts) use the same evaluator inside QuickJS. Rebuild the engine with `npm run build:runtime`.
