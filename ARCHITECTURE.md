# Lightflow runtime

[Setup and examples](README.md) · [Decision records](adr.md)

The Lightflow hub creates one wrapper per physical output. Each composite subentry creates a Home Assistant light group that forwards commands to those wrappers and tracks their state. The group maps explicit brightness targets before forwarding them. Each wrapper owns its controller, so overlapping groups share the same requests and transitions. Older standalone entries keep their original multi-output controller. Dashboard commands set the steady input. Automations submit requests to the engine. Each physical light or switch receives a target suited to its capabilities.

```text
light.turn_on / turn_off       lightflow.request / play / inhibit / release
         steady input          ordered requests
                     \         /
                         |
             filter and select owners
                         |
              plan a native fade or a steady target
                         |
 sun.sun elevation -> adjust the composite target color
                         |
             distribute across members
                         |
        adapt, deduplicate and call lights or switches
```

## Home Assistant and the engine

The [TypeScript engine](engine/README.md) runs every lamp, including lamps with no animations. The installation includes [its generated bundle](custom_components/lightflow/dist/engine.js) and QuickJS WASM. Home Assistant needs Wasmtime, already in the integration requirements. Node.js is a build tool.

[The Python host](custom_components/lightflow/controller.py) reads capabilities, member reports, selected curve segments and solar observations. It gives the engine member positions in place of entity IDs. [The runtime](custom_components/lightflow/runtime.py) batches simultaneous requests, including sibling wrappers that need to dispatch in the same event loop turn for Zigbee routing. One task owns the trusted QuickJS store. The HA executor imports Wasmtime, compiles the module once per process, loads the bundle once per store and runs the computations and JSON conversions. The trusted VM has no module loader. Its only entry point takes a JSON string as a function argument.

Each controller owns the [steady input](custom_components/lightflow/controls.py) and retains the last committed engine snapshot in memory. Power is encoded in the level. Zero is explicit off, and a missing channel inherits the adopted baseline. The last nonzero level supplies a plain turn-on. A dashboard edit stages the complete destination under the lamp lock. The controller commits it with the plan, so a failed or superseded computation cannot change the saved selection. An invalid edit leaves it unchanged. A VM trap discards the store, so the next call can reload the bundle and resume from that snapshot. The final controller unload and HA shutdown free the store. User collections and the type stripper run in a separate process with a separate queue. Even a stopped or busy animation worker leaves ordinary lighting controls available.

## From an event to a target

[light.py](custom_components/lightflow/light.py) translates dashboard changes into input edits. [services.py](custom_components/lightflow/services.py) registers actions with Home Assistant's batched entity service API, which resolves targets and checks permissions. All lamps in a call use the same start time.

[requests.ts](engine/requests.ts) keeps requests in creation order. Updating a lease in place retains its tie order. Replaying a preset restarts it. Inhibitors mask the union of the selected sources while deadlines continue to advance. Releasing a key removes the corresponding request or mask.

[timing.ts](engine/timing.ts) resolves brightness and color independently. Highest priority wins, with the newest request breaking a tie. Missing brightness inherits. A value of zero explicitly switches off. A color-only request cannot light a dark room.

| Source | Priority | Lifetime |
| --- | ---: | --- |
| Blackout | 100 | Until release or optional timeout |
| Notification | 80 | Duration of the pulse |
| Manual | 60 | Dashboard change, release or requested timeout |
| Motion | 40 | Renewable, 90 seconds by default |
| Scene | 20 | Until replaced or released |
| Base | 0 | Adopted initial state |

The effect picker explicitly starts a scene, including from off. A loop requested by automation respects dashboard off. A notification normally skips a dark lamp. Its optional wake flag can cross manual off while blackout still wins. Powering off a virtual lamp cancels pending and active scenes as well as playing notifications.

Only dimmers advertising native transitions play scenes and notifications. For other members, `steady` removes both sources, including pulses with wake enabled. During playback the engine ranks the existing manual channels at base priority unless the user overrides the color or the scene must respect manual off. Motion can override them, blackout forces off and a dark fixed member stays dark. The slider updates the steady brightness, which scales the current and future scenes. Removing the scene restores normal arbitration over the same input. Effect Off alone never creates a brightness or color edit.

## Timing

Animations produce timed Bézier curves in Oklab. Each wrapper scales the incoming curve by the cube root of its steady brightness before blending in the entry transition or a notification. The engine holds the final color until the next curve, replacement or release. Manual brightness ramps remain linear.

A notification carries a timed mix weight. At 400 ms intervals it passes through 0, 1, 0.25, 1, 0.25 and 0. The engine resolves the live brightness and color owners at each step, then interpolates the resulting Oklab point toward 2700 K. A steady color, black, a scene and a scene with either channel overridden all use this mix. The next command ends by the next weight change, cue boundary, fade endpoint or winning lease expiry. New edits sample the underlying channels, so the pulse cannot become the start of a manual fade or scene entry.

At zero weight the renderer uses the original level and color coordinates directly. This preserves exact native targets such as kelvin and xy. The last pulse leg meets the baseline at two seconds, even if a longer transition or scene continues afterward. Steady lamps can then go idle. Ordinary manual fades still use native transitions.

Bundled and user animations start immediately. The engine captures each member's estimated output before replacing the old request and blends it with the running scene using a linear Oklab mix weight. A temporary notification stays separate from the captured background. One transition spans all incoming cues, including a final held endpoint. The command can override the default duration, including setting it to zero.

[native.ts](engine/native.ts) uses the same interpolation to predict a candidate command and to estimate a command already in flight. Each member keeps one transition with its source, destination and dispatch times. Brightness and xy interpolate linearly, hue follows the shorter arc, and white temperature interpolates in reciprocal kelvin. Mixed color and temperature endpoints use the member's chromatic controls. Without command history the engine uses the latest observation. A color-only edit split at a brightness deadline continues from that member's estimated color toward the adjusted destination over the time remaining. The source already includes adaptive adjustments.

On restore or after an override, a lamp following both scene channels makes one native transition to the scene value at the return deadline, bounded by the current cue and the device transition limit. The animation clock keeps running. A settings refresh during the 50 ms command gap preserves the pending deadline. If the gap delays dispatch past that deadline, the lamp applies the current value at the first opportunity. After dispatch, settings changes can replan the running fade. A manual color fade over a moving scene keeps its own deadline across shorter brightness commands.

[controller.ts](engine/controller.ts) returns an absolute monotonic deadline or null for idle. The HA host reconciles a single alarm per lamp. It wakes for relevant keyframes, request deadlines, member ramp boundaries, switch thresholds and duration caps. The planner samples the outgoing owners at each fade endpoint. A held request retains its base color and level up to its expiry. The next callback resolves the new winners.

For a valid sun reading the engine first collects the exact endpoint times it needs. The executor supplies Astral samples at those times, then the engine repeats the same calculation with the forecast. Only the final plan can reach the lamp. If Astral fails or gives a non-finite result, this lamp uses its last observed elevation for the current plan and retries forecasting on the next update. Other lamps in the batch still receive their commands. Lightflow adds the change in Astral elevation since the timestamp of the last `sun.sun` reading to that reading, using Home Assistant's configured observer. This accounts for several fades between reports. A new report informs the next segment without restarting the current one. Losing or regaining the sun source triggers an immediate recalculation.

For a steady lamp, a solar fade starts after any requested transition or return fade. It ends at the earliest of five minutes, the lamp's duration limit or the winning request's expiry. When the current and predicted colors are identical after bulb limits, the lamp waits for another event or expiry.

The `breathe` loop fades Oklab gain linearly between the cube roots of 20% and 80% over 30 seconds in each direction. The resulting intensity is about 43% halfway up. A pulse that ends at second 26 lands at about 69% and leaves four seconds to reach 80%.

Commands run concurrently across bulbs. A per-lamp lock orders snapshot changes through dispatch. A queued edit retains its original start time and lease duration. The planner resolves its output at the time the writer becomes free. A new alarm invalidates callbacks from the old one. A due playback cue takes precedence over a simultaneous lamp alarm. A failed send invalidates that member’s command history on the next update. An already dispatched command may still reach a bulb. Unload cancels the alarm, detaches playback, removes subscriptions and drains outstanding calls.

## Brightness and color

[layout.ts](engine/layout.ts) maps composite brightness and calculates threshold crossings. Each dimmer follows lamp brightness one-to-one by default. With settings in percent, its output is `maximum × clamp((brightness − start) / (end − start), 0, 1)`. The renderer maps the final brightness after mixing the entry and any notification, leaving chromaticity unchanged. To fade from an existing output, it first recovers the corresponding input level so the ramp applies once. Manual fades split at ramp boundaries. The curve renderer accounts for the mapping when estimating device error. A dimmer without transition support jumps directly to the steady destination and applies adaptive color only when its steady target changes.

Switches and on/off lights turn on at or above their threshold. A zero threshold means any positive brightness. During a manual fade, a switch changes state when the steady brightness crosses its threshold. If a pulse or scene is in progress, that fade starts from the level the switch was following before the animation.

[host.ts](engine/host.ts) resolves the controls separately, excluding scene and notification curves and showing manual destinations before [color.ts](engine/color.ts) adjustments. A scene or pulse lighting a dark lamp exposes the remembered level so Home Assistant keeps the effect picker available. Python saves the adopted baseline, last level, dashboard target and untimed blackouts. For bundled scenes it also saves the request key, effect name, wall-clock epoch and which channels override the scene. When reading older preferences, Python combines the former `steady` fallback with any newer `manual` channels. A pending preset defers hardware output until its initial cues arrive. With either adjustment enabled, a missing color defaults to 5000 K. Solar elevation maps linearly from −6° to +30° into daylight `D` between 0 and 1, using 0.5 when unavailable. The reference white is `W = 2700 + 2300 × D` kelvin. Disabling daylight sets `D = 1` and removes the sun subscription. Daylight changes never turn on an idle lamp.

For base temperature `K`, the daylight adjustment uses `1 / (1/K + 1/W − 1/5000)`. Dimming then moves this result toward 2000 K by the fraction `1 − B`, where `B` is the composite brightness at the planned fade endpoint. Warming stops at 2000 K and leaves already warmer requests alone. For the default 5000 K base this preserves the original curve `2000 + B × (700 + 2300 × D)`.

For hue and saturation, dimming moves `W` toward 2000 K by `(1 − B) × (1 − S)²`, with original saturation `S` from 0 to 1. Lightflow multiplies RGB channels by the ratios between Home Assistant's RGB estimates for this white and 5000 K, then converts back to hue and saturation. A pure RGB primary retains its hue. With dimming warmth disabled, both calculations use `B = 1` for color only.

[output.ts](engine/output.ts) adapts each target to the member before the engine compares it with the last command. [output.py](custom_components/lightflow/output.py) supplies capabilities and translates planned commands to HA service arguments. A new endpoint can interrupt an old fade even if the destination is unchanged. When a color lamp needs more subdivisions than a plain dimmer, the dimmer continues its own native transition until its deadline. Color-capable lamps still share one duration for both channels. Lights without color support receive brightness alone. [Diagnostics](custom_components/lightflow/diagnostics.py) report winners, remaining leases, masked sources and faults by member position.

## Hardware boundary

Tests exercise the real Home Assistant runtime with simulated bulbs. They check command values, ordering and timing. A bulb's actual interpolation, command latency, ability to cancel a fade and behavior when fading to or from off require testing on actual hardware. Try the [Lightflow interruption demo](README.md#try-an-interruption).


## TypeScript playback

The integration scans the configuration directory’s `lightflow/*.ts` files on startup and every five seconds. It caches registrations by file metadata. New and changed modules run in disposable guests to enumerate their SDK registrations without invoking the playback entry point. Wrappers publish `collection/id` effects through HA’s light capabilities and composites inherit them through the group state. Choosing a composite effect starts one ordered selection so per-member fades remain coordinated. Custom animations use the composite brightness curves. The bundled presets keep each wrapper’s own brightness scale, including after reload.

Bundled and custom animations use the same rolling playback. Every play reads the collection and starts a fresh guest. Animations can finish or keep running for as long as needed. In [presets.ts](custom_components/lightflow/animations/presets.ts), `spectrum` combines the gain from `breathe` with six ten-second color fades in Oklab. On reload, wrappers added together with the same preset, request key and saved start share a guest. The preset’s `resume` function uses elapsed time to build an animation starting at the restored phase. Subsequent fades use their full duration.

`lightflow.animate` snapshots an ordered selection of wrappers and reads a local collection on the executor. A single lazily started Python subprocess loads Wasmtime. It shares the compiled QuickJS module and allocates an isolated store for each run. A separate disposable guest strips TypeScript with Sucrase. The worker supplies only the built-in `lightflow/v1` module, stubs system imports and bounds memory, fuel and output. HA serializes requests, times out the worker and validates cue data before use. A failed worker starts afresh on the next play. Running scripts cannot restore JS continuations after process loss.

The [v1 SDK](engine/animation/index.ts) resolves a single selection in the isolated worker. Synchronous generators receive virtual seconds and lamp metadata when they resume. An empty yield requests the same context immediately. A top-level step or sequence starts at black. An animation supplies its own initial colors. Playback tracks the previous endpoint for each lamp and prepends it to the Bézier controls of the next step. An array assigns independent steps or sequences to lamps in order, repeating or truncating the pattern. Each child inherits its own starting value and sees one lamp. The parent resumes when the last assigned child finishes. The `sequence`, `loop`, `repeat` and `enter` helpers return generator factories.

`from(start, body)` pairs a step or sequence with an initial value to produce an `Animation<A>`. Its `start` holds the value and `run` is a `Sequence<A>`. A `GroupAnimation<A>` can supply a shared starting value or a pure function of the lamp index. The SDK converts palette shorthand to a repeating lookup. `mix` combines three inputs with known starts, including the weight. It computes the mixed start at each requested index and runs each branch from its own start. Nested mixes never expand the common period of the palettes. Use `enter` to turn an animation into a sequence that first fades to its declared start.

Each branch tracks integer virtual microseconds. Playback consumes zero-duration holds before scheduling, so every finite deadline advances time. The scheduler wakes only the branches whose deadlines have arrived. Mixing splits curves at each lamp's input deadlines and where the weight crosses 0 or 1. Outside that range it follows the selected input. Inside it combines the pieces using Bernstein multiplication, preserving the original weight controls even when individual controls exceed the limits. A neighbouring lamp's shorter fade leaves an ongoing transition intact.

`Sequence<A>` and `GroupSequence<A>` are generator factories whose generators receive the same `Context` for colors and numbers. A sequence yields one shared step at a time, regardless of the lamp count. A group sequence can also distribute work across lamps. Each lamp list entry must be a step or a single-lamp sequence. When all three inputs to `mix` are shared, its generator yields one step for the whole selection. Generators delegate with `yield*` and share the caller's virtual clock.

Playback plans ten seconds initially and refills five seconds at a time. The worker groups identical curves by lamp index and omits unchanged holds. The cue queue carries indices, timestamps, Oklab controls and durations. Both the host and engine accept any finite control coordinates. The renderer clamps lightness to 0–1 when converting an evaluated color to a lamp level or tint. The host batches due curves by wrapper and uses a shared HA context for the Zigbee router. Author callbacks stay in the isolated guest.

The worker forwards bounded console messages separately from cues, including on ordinary script errors. The SDK timestamps them at the virtual deadline being evaluated, including any restored elapsed time. Home Assistant logs them on receipt with the collection and animation ID, or the filename during discovery.

A scene supplies both brightness and color to arbitration. The [renderer](engine/animation/render.ts) adjusts the white point on scene controls or mixed notification samples while preserving peak intensity. It uses the scene’s second differences to estimate the number of segments and checks candidate device fades at three interior times. The conversion check and time-varying redshift are approximations. The engine issues only the next command and replans at its deadline. A discontinuity can use an immediate command followed by a 50 ms gap. Virtual time keeps advancing. The renderer prefers direct XYZ-to-xy chromaticity for XY members, falls back to HS for other color members and projects onto supported white or dimmer controls. It estimates level from peak linear sRGB and applies the configured mappings. Firmware interpolation and actual gamut are device-dependent.

Each wrapper detaches independently on release, replacement or unload. Dispatch and failure callbacks check the playback instance under the lamp lock, including when a replacement reuses the same key. The last detach cancels timers and frees the VM. A finite animation frees its VM after planning finishes and holds its final scene until released.
