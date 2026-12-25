# Lightflow runtime

[Setup and examples](README.md) · [Decision records](adr.md)

The Lightflow hub creates one wrapper per physical output. Each composite subentry creates a Home Assistant light group that forwards commands to those wrappers and tracks their state. The group maps explicit brightness targets before forwarding them. Each wrapper owns its controller, so overlapping groups share the same requests and transitions. Older standalone entries keep their original multi-output controller. Dashboard commands and automations change its requests. Each physical light or switch receives a target suited to its capabilities.

```text
light.turn_on / turn_off       lightflow.request / play / inhibit / release
                     \         /
                  ordered requests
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

## From an event to a target

[light.py](custom_components/lightflow/light.py) translates dashboard changes into manual requests. [services.py](custom_components/lightflow/services.py) registers actions with Home Assistant's batched entity service API, which resolves targets and checks permissions. All lamps in a call use the same start time.

[lamp.py](custom_components/lightflow/lamp.py) keeps requests in creation order. Updating a lease in place retains its tie order. Replaying a preset restarts it. Inhibitors mask the union of the selected sources while deadlines continue to advance. Releasing a key removes the corresponding request or mask.

[engine.py](custom_components/lightflow/engine.py) resolves brightness and color independently. Highest priority wins, with the newest request breaking a tie. Missing brightness inherits. A value of zero explicitly switches off. A color-only request cannot light a dark room.

| Source | Priority | Lifetime |
| --- | ---: | --- |
| Blackout | 100 | Until release or optional timeout |
| Notification | 80 | Duration of the pulse |
| Manual | 60 | Dashboard change, release or requested timeout |
| Motion | 40 | Renewable, 90 seconds by default |
| Scene | 20 | Until replaced or released |
| Base | 0 | Adopted initial state |

The effect picker explicitly starts a scene, including from off. A loop requested by automation respects dashboard off. A notification normally skips a dark lamp. Its optional wake flag can cross manual off while blackout still wins. The dashboard's off command cancels playing notifications.

Only dimmers advertising native transitions play scenes and notifications. For other members, `Lamp.steady` removes both sources, including pulses with wake enabled. Starting a scene preserves the previous dashboard target at base priority for these members. Motion can override it, blackout forces off and a dark member stays dark if the scene is the only request. The held target survives scene replacement and reload. Releasing the scene clears it.

## Timing

A looping track samples `(now - start) % duration`. Between keyframes, brightness is linear and hue travels the shorter arc around the color wheel. Finite tracks hold their final value until the request expires or is replaced.

[controller.py](custom_components/lightflow/controller.py) owns one timer per lamp. It wakes for relevant keyframes, request deadlines, member ramp boundaries, switch thresholds and duration caps. The planner samples the outgoing owners at each fade endpoint. A held request retains its base color and level up to its expiry. The next callback resolves the new winners.

Each fade uses the predicted elevation at its endpoint. Lightflow adds the change in Astral elevation since the timestamp of the last `sun.sun` reading to that reading, using Home Assistant's configured observer. This accounts for several fades between reports. A new report informs the next segment without restarting the current one. Losing or regaining the sun source triggers an immediate recalculation.

For a steady lamp, a solar fade starts after any requested transition or return fade. It ends at the earliest of five minutes, the lamp's duration limit or the winning request's expiry. When the current and predicted colors are identical after bulb limits, the lamp waits for another event or expiry.

For the 60-second `breathe` loop, the rising half is `B(t) = 0.20 + 0.02 × t`. If an alert ends at second 26 the logical brightness is 72%. A 0.5-second return targets 73% at second 26.5, then reaches 80% in the remaining 3.5 seconds. A zero return sends the current value immediately and gives the device a separate command interval before the next fade.

Commands run concurrently across bulbs. A lock serializes updates to the lamp. Each change invalidates obsolete queued work. An already dispatched command may still reach a bulb, so the latest plan is applied after it finishes. Unload cancels the timer, removes subscriptions and drains outstanding calls.

## Brightness and color

Each dimmer follows lamp brightness one-to-one by default. With settings in percent, its output is `maximum × clamp((brightness − start) / (end − start), 0, 1)`. Native fades split at ramp boundaries. A dimmer without transition support jumps directly to the steady destination and applies adaptive color only when its steady target changes.

Switches and on/off lights turn on at or above their threshold. A zero threshold means any positive brightness. During a manual fade, a switch changes state when the steady brightness crosses its threshold. If a pulse or scene is in progress, that fade starts from the level the switch was following before the animation.

The lamp publishes the winning base color and saves durable requests before adjustments. With either adjustment enabled, a missing color defaults to 5000 K. Solar elevation maps linearly from −6° to +30° into daylight `D` between 0 and 1, using 0.5 when unavailable. The reference white is `W = 2700 + 2300 × D` kelvin. Disabling daylight sets `D = 1` and removes the sun subscription. Daylight changes never turn on an idle lamp.

For base temperature `K`, the daylight adjustment uses `1 / (1/K + 1/W − 1/5000)`. Dimming then moves this result toward 2000 K by the fraction `1 − B`, where `B` is the composite brightness at the planned fade endpoint. Warming stops at 2000 K and leaves already warmer requests alone. For the default 5000 K base this preserves the original curve `2000 + B × (700 + 2300 × D)`.

For hue and saturation, dimming moves `W` toward 2000 K by `(1 − B) × (1 − S)²`, with original saturation `S` from 0 to 1. Lightflow multiplies RGB channels by the ratios between Home Assistant's RGB estimates for this white and 5000 K, then converts back to hue and saturation. A pure RGB primary retains its hue. With dimming warmth disabled, both calculations use `B = 1` for color only.

[output.py](custom_components/lightflow/output.py) adapts each target to the member before the controller compares it with the last command. A new endpoint can interrupt an old fade even if the destination is unchanged. Lights without color support receive brightness alone. [Diagnostics](custom_components/lightflow/diagnostics.py) report winners, remaining leases, masked sources and faults by member position.

## Hardware boundary

Tests exercise the real Home Assistant runtime with simulated bulbs. They check command values, ordering and timing. A bulb's actual interpolation, command latency, ability to cancel a fade and behavior when fading to or from off require testing on actual hardware. Try the [Lightflow interruption demo](README.md#try-an-interruption).


## TypeScript playback

The integration scans the configuration directory’s `lightflow/*.ts` files on startup and every five seconds. It caches registrations by file metadata. New and changed modules run in disposable guests to enumerate their SDK registrations without invoking the playback entry point. Wrappers publish `collection/id` effects through HA’s light capabilities and composites inherit them through the group state. Choosing a composite effect starts one ordered selection so per-member fades remain coordinated. Custom animations use the composite brightness curves. The bundled presets keep each wrapper’s own brightness scale, including after reload.

Bundled and custom animations use the same rolling playback. Every play reads the collection and starts a fresh guest. Programs can finish or keep running for as long as needed. The 60-second periods belong to `breathe` and `spectrum` in `presets.ts`. On reload, wrappers added together with the same preset, request key and saved start share a guest. Lightflow passes the elapsed time since that start to the guest through `now()`. Each of these two programs computes its current phase and the remaining time to its next target.

`lightflow.animate` snapshots an ordered selection of wrappers and reads a local collection on the executor. A single lazily started Python subprocess loads Wasmtime. It shares the compiled QuickJS module and allocates an isolated store for each run. A separate disposable guest strips TypeScript with Sucrase. The worker supplies only the built-in `lightflow/v1` module, stubs system imports and bounds memory, fuel, job counts and output. HA serializes requests, times out the worker and validates cue data before use. A failed worker starts afresh on the next play. Running scripts cannot restore JS continuations after process loss.

QuickJS seeds `Math.random()` at context creation. The worker supplies a fixed synthetic WASI timestamp in milliseconds derived from the CRC32 of the run ID or an explicit `lightflow.animate` seed. Compilation and discovery use zero. Advancing virtual time and refilling the queue leave the random sequence intact.

The guest walks lists in sequence and invokes generator factories on each use. `repeat` is itself a generator factory, so repeating a list or function requires no precomputed timeline. A yielded child runs to completion before its parent resumes. Each guest has one clock in integer virtual microseconds. The scheduler sets it to the next deadline before resuming the branches due there. The SDK's `now()` and the entry point's `now` callback read this clock plus the restored offset, in seconds. Parallel branches advance at the earliest pending deadline. Finished inputs retain their final value without scheduling more work. A composition ends when its last input finishes.

Simple fades cross the worker boundary as direct targets. For `mix`, `min`, `max` and `clamp` the guest sends bounded expressions for the current interval. Each ramp retains its original start and end times. Python resolves the initial value per lamp at dispatch and reuses it across slices. A zero-weight overlay can leave a native background fade running until the weight changes. For curved intervals the player checks intermediate samples and uses up to eight pieces per channel, keeping each added piece at least 100 ms long. These are approximation heuristics. The guest tracks changes and ramp endpoints separately for brightness and color. Changing one channel leaves the other channel’s trajectory intact. Settled expressions are resolved once per lamp. Subsequent intervals reference their saved values and drop unused ones, so repeated mixes do not serialize the entire history. Playback merges worker cues with pending pieces in time order. Replacing a channel discards that lamp’s remaining pieces on that channel.

Playback starts with ten seconds of commands and replenishes five seconds at a time. Above 1× those windows use virtual seconds so a faster run stays within the worker’s computation budget. Each dispatch folds due commands into independent brightness and color tracks. The same HA context groups concurrent writes through the existing Zigbee router. A script changes a scene request, so existing inhibitors, priority resolution, adaptive color, device limits and notification recovery still apply. When brightness and color have different deadlines, the planner samples both at the earlier boundary for bulbs that render both. A color change leaves an in-flight brightness transition running on dimmers that cannot render the change. A playback cue at that boundary takes precedence over a simultaneous controller timer. White transitions interpolate reciprocal temperature. Spectrum follows the hue wheel and other script color fades follow a straight line in CIE xy. These are predictions of device behavior.

Each wrapper detaches independently on release, replacement or unload. The last detach cancels timers and frees the VM. A finite program frees its VM after planning finishes and holds its final scene until released. Built-in scenes retain their existing restoration and hue semantics.
