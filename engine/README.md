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

One state per wrapper or legacy multi-output lamp. Pass a complete, validated snapshot and monotonic seconds on each call. Treat inputs and returned state as immutable. State survives a JSON round trip. Omit unspecified fields. Levels are 0–1, hardware brightness is 0–255, mappings use percent, and color is kelvin, `[degrees, percent]` or `{x, y}`. A member's `kelvin` range enables temperature and `chromatic` enables HA color conversion.

- Dispatch `commands` once. Zero brightness means off. Serialize updates per lamp and report unsuccessful IDs with `failed` before the next plan. `observe` distinguishes device reports, direct user control and availability changes.
- Replace the lamp timer with `state.wake` (absolute seconds, `null` for idle). Deliver `tick` at or after that deadline. `state.frame` holds unadjusted winners and their own boundary. `state.brightness` reports a manual destination throughout its fade.
- Start a `scene` with its first due cues. Omit the key for dashboard selection. Feed subsequent `cues` for that key in timestamp order, batching missed cues before a simultaneous tick. The host schedules future cues, discards superseded runs even if keys repeat, and can set `keepManual` for edits during startup. The existing programs supply the loops and restored phases.
- `estimate` samples known intent in active, steady, scene or takeover mode. For mapped scripts, seed `initialLevel` with `compositeLevel` across wrappers, using takeover estimates at immediate replacement or scene estimates at a delayed first cue. For dashboard groups, forward `mapComposite` targets as manual edits with the group duration. Reuse its ramp only while every wrapper still follows that command.
- Supply `sun` as elevation in degrees or ordered forecasts in the same clock. Samples interpolate linearly and hold at the ends. Missing sun uses half daylight. Send `sun` on reports and `curves` when selected Bézier segments change.

## Home Assistant host

[host.ts](host.ts) is the private entry point of the [packaged bundle](../custom_components/lightflow/engine.js). The portable exports in [index.ts](index.ts) have no platform or animation SDK imports.

| Engine source | Responsibility |
| --- | --- |
| [requests](requests.ts) | Requests, masks, manual edits, held targets, due cues and durable preferences |
| [timing](timing.ts), [layout](layout.ts) | Arbitration, tracks, native segments, calibration, group ramps and switch crossings |
| [color](color.ts), [output](output.ts) | Color interpolation, daylight, dimming, response curves and device adaptation |
| [controller](controller.ts) | Adoption, observations, command history, deadlines and logical brightness |
| [host](host.ts) | Batched steps, group edits, shared animation seeds, published color mode and restore data |

[The HA controller](../custom_components/lightflow/controller.py) sends whitelisted observations and settings. A queued step can supply an earlier edit time with `at` so delays count towards leases and fades. With a solar reading the host first collects the times sampled by the step using the optional `forecast` set. Those times depend on the requested tracks and hardware limits. HA calculates the exact elevations off the event loop and supplies them as ordered samples for the committed step. A missing reading needs one pass.

The host keeps the serialized snapshot in memory, sends unsuccessful member positions back before the next plan and schedules the returned alarm. A deferred restore initializes durable intent while the animation worker resumes a shared preset. Python owns the wall-time epoch, selection and cancellation of runs, future cue timers, HA dispatch and Zigbee routing. See the [runtime architecture](../ARCHITECTURE.md) for VM lifetimes and restoration.

## Checks

From the repository root with Node 24 and uv, run `npm ci --prefix frontend` once, then

```sh
frontend/node_modules/.bin/tsc -p engine
frontend/node_modules/.bin/oxlint --deny-warnings engine
npm run runtime --prefix frontend
node --test engine/tests/*.test.mjs
./test
```

[Reference fixtures](tests/reference.json) freeze the previous Python implementation’s simulated frames, commands, deadlines, tracks and color conversions at commit `8537014`. Node replays the traces through both the portable source and the actual installed bundle on QuickJS WASM. The HA suite exercises the same bundle through Wasmtime with simulated bulbs. Estimates describe intent. Physical interpolation, cancellation and latency depend on the device.
