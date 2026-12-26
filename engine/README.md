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

## Port boundary

| TypeScript | Python behavior |
| --- | --- |
| [timing](timing.ts), [layout](layout.ts) | `engine.py` tracks, arbitration, segments, calibration and `light.py` group ramps |
| [requests](requests.ts) | `lamp.py` and due cue folding from `animations/playback.py` |
| [color](color.ts), [output](output.ts) | `curves.evaluate`, `output.py` and the color estimates used from HA |
| [controller](controller.ts) | `controller.py` decisions, member history and `light.py` dashboard intent |

This trusted core has no platform imports. Keep author programs in separate guests and pass only decoded data. HA still runs Python. The host owns validation, capabilities and observations, solar prediction, selection, queueing, timers, service calls, Zigbee and storage. Save `preferences(state.intent)` for managed lamps alongside the scene epoch. The host converts wall time to resumed cues for `restore`. The existing restore schema needs an adapter.

## Checks

From the repository root with Node 24 and uv, run `npm ci --prefix frontend` once, then

```sh
frontend/node_modules/.bin/tsc -p engine
frontend/node_modules/.bin/oxlint --deny-warnings engine
node --test engine/tests/*.test.mjs
```

The [Python reference](tests/reference.py) produces fresh simulated controller traces. Tests compare frames, commands and deadlines in Node and an in-memory bundle on the packaged QuickJS WASM. Integration still needs end-to-end checks for HA state and color-mode publication, clock alignment, shared playback and cancellation, restore, failed or concurrent writes, and forecast accuracy. Estimates describe intent. Physical interpolation and latency remain device-dependent.
