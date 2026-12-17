# Lightflow design

## One writer per physical light

Give each virtual lamp a controller. Sensors, dashboards, scenes and notifications submit requests to that controller. Only its output adapter calls physical lights. Reject duplicate members, recursive groups and overlapping ownership during setup. Use HA areas or groups of **virtual** lamps for room commands. For coordinated scenes pass the same start time to each controller.

The essential question is “what should this lamp look like at time t?” Keep the requests and their clocks. A saved bulb state cannot tell us whether motion has since expired, the sun has set or a scene has advanced.

```text
HA light calls, automations, timers       sun elevation / local schedule
                 |                                  |
          request registry                          |
                 |                                  |
         filter and arbitrate                       |
                 |                                  |
            sample tracks ───────────────> resolve automatic white
                                                    |
                                      distribute level across bulbs
                                                    |
                                      plan next native fade per bulb
                                                    |
                                      HA light.turn_on / turn_off
```

## Interaction contract

A request has a stable key within the lamp, a source class, priority, creation sequence, start time, optional expiry, and one or both of level and color. The registry replaces by key. Renewing a lease extends its deadline without restarting its clock or changing its tie order. Explicit replay gets a new start and sequence. A cancellation removes only that key. Ignore an old expiry callback after renewal.

Proposed defaults, all configurable except the master disable.

| Priority | Source | Behavior |
| ---: | --- | --- |
| 0 | Base | Off initially. Remember the last nonzero user level for the next turn-on. |
| 20 | Scene | Time-indexed level and/or color, looping or finite. |
| 40 | Motion | Temporary level, inherits color. Renew on activity. |
| 60 | Manual | Dashboard changes win on the channels touched until released or a configured timeout. |
| 80 | Notification | Bounded one-shot. By default skip if dark, including manual off. |
| 100 | Blackout | Force zero regardless of other requests until explicitly cleared. |

1. Drop expired and inhibited requests. Inhibitors are independent named filters by key or source class. Combine by union. They never emit a color or level. An inhibit on motion during movie mode suppresses pending and new motion requests. Their leases continue to age. Use cancellation instead if reopening should require fresh motion.
2. Resolve level and color separately by highest priority, newest creation on ties. Level zero is explicit off. Missing level inherits, with off as the final fallback. Color is one value, either automatic white, absolute kelvin, or a chromatic target. A white-only request never wakes a lamp. Explicit automatic white can mask a scene's hue.
3. Derive automatic white from the **resolved** level and daylight. A motion boost over a blue scene stays blue. A reading request can specify 3500 K to replace blue. A manual dim changes warmth only in automatic mode.
4. Re-evaluate on every change. A bell over motion returns to motion if still active, otherwise to the current scene. Two bells with the same key restart one effect. Distinct notifications compete by priority and sequence. Drop a finite effect that ended while hidden. Never replay a backlog.

Manual off installs a persistent zero-level request and suppresses ordinary notifications. Explicit turn-on clears that request. A deliberate wake-capable alert may outrank manual off, but blackout always wins. A separate **disable** switch stops all writes, cancels timers and leaves hardware alone. It cannot stop an already dispatched fade. Re-enable by resolving current requests.

For an unmanaged steady color, adopt the last trustworthy reported level and color as a base when enabling control. With no trustworthy baseline, leave the lamp alone until a user command establishes one. An outside animation cannot be reconstructed from a snapshot. Exact phase requires a Lightflow-owned timeline.

## Time, stitching and interruption

Use monotonic elapsed seconds for playback and leases. A looping track samples `(now - start) % duration`. Require increasing keyframe offsets beginning at zero and a matching last value for a seamless loop. Finite tracks expire at the end unless explicitly latched. Use a separate wall clock for the solar schedule. A clock correction should change daylight without skipping a cue.

- At a steady boundary, compute the earliest next visible keyframe, lease change, solar update, bulb threshold, or device duration limit. Split further if a nonlinear curve exceeds the configured error tolerance. Sample the outgoing requests at that endpoint **before** applying discontinuous changes. Otherwise a bell can fade away during its intended hold.
- Send one target per changed bulb with transition equal to remaining seconds. At zero use turn-off with transition. Schedule a single wake at the earliest boundary. No per-frame polling. Skip unchanged holds, but replace a pending fade if its trajectory is obsolete even when its destination matches.
- On interruption, invalidate future commands and retarget immediately. For exact logical return at second 27, request the scene's 74% with zero transition, then continue toward 80% at second 30. For a softer return over 0.5 s, aim at **75% at 27.5 s** and continue with 2.5 s left. Clip the join at the next boundary and replan if another event arrives. Do not send both commands back-to-back to devices that coalesce writes.
- On a late callback, sample now and shorten the remaining segment. Skip elapsed segments. Serialize updates per lamp, coalesce rapid slider changes and check a generation counter before dispatch. Send different members concurrently with bounded concurrency. A stale in-flight command may still land. Reconcile against the latest plan on completion.

Home Assistant exposes transition seconds and supported color modes through [LightEntity](https://contributors.home-assistant.io/core/entities/light/) and [light actions](https://www.home-assistant.io/integrations/light/). Treat capability flags as a starting point. Verify fade interruption, minimum duration, long fade limits, off transitions and combined brightness/color changes per device. Native fading alone cannot guarantee seamless stitching, identical interpolation, synchronized arrivals or immediate preemption. A device that queues fades needs short segments to bound takeover delay. Report unsupported behavior and offer a conservative duration cap.

For color tracks start with linear segments in one supported mode per track. Represent hue wrap explicitly, e.g. 350° to 10° through 0°. Convert endpoints to each member's mode, clamp gamut and subdivide where needed. Keep automatic white separate from chromatic animation. A brightness-only lamp can still play the level track. For color-only notifications require a visible level fallback or report that the lamp cannot render the effect.

## Daylight and virtual lamps

Use [Sun](https://www.home-assistant.io/integrations/sun/) elevation or a local-time profile. A first profile could ramp daylight D from 0 to 1 between −6° and +30°, clamped outside that range. Allow separate morning and evening curves, a bedtime cap, and a time-only fallback when solar data is missing. Update on solar changes or a bounded timer, interpolating to the next sample. The profile supplies white and optionally a preferred base level. It never switches on a dark room by itself.

For normalized lamp level B, the prototype uses `K = 2000 + B × (700 + 2300 × D)`. At half brightness that gives 2350 K at night and 3500 K by day. Compute this once for the lamp, then clamp to each member's kelvin range. An absolute color bypasses the formula. Expose a common usable white range where available. Make mixed-capability behavior explicit during setup. Fixed-white bulbs only dim.

For N equal bulbs ordered by preference, bulb i (zero-based) gets `clamp(N × B − i, 0, 1)`. The first bulb stays lit longest. At 50% three bulbs get 100%, 50%, 0%. Summed nominal light output is linear. Split a 100% to 0% fade at ⅔ and ⅓ so each bulb actually fades in its own interval. Apply the same lamp white to every lit bulb, including those already at full brightness.

This assumes comparable bulbs and linear output. Later use measured lumen weights, minimum stable levels, per-bulb curves, and hysteresis near cutoff to avoid chatter. Offer overlapping ramps for shades where turning off one side is distracting. A failed member should be marked degraded and rejoin at current phase on recovery. Keep the remaining assignments stable by default to avoid sudden brightening.

## Home Assistant boundary

Proposed domain `lightflow`. Start with one config entry per virtual lamp, ordered members and editable options. Keep the engine independent of HA imports.

| Module under custom_components/lightflow | Responsibility |
| --- | --- |
| manifest.json, config_flow.py | Versioned custom component, membership validation, capability summary and options |
| __init__.py | Set up entry runtime, register domain actions once, forward platforms and unload cleanly |
| light.py | One LightEntity per lamp. Translate turn-on, turn-off, transition and effect selection into requests |
| engine.py, tracks.py | Pure arbitration, daylight and timeline evaluation with injected clocks |
| planner.py | Member mapping, boundary splitting, joins, capability adaptation |
| controller.py, output.py | Event subscriptions, timer, serialized reconciliation and physical service calls |
| services.yaml, diagnostics.py | Action selectors and redacted trace of winners, masks, next wake and member faults |

Advertise only supported modes and features. Show logical on/off, level, color and selected effect through the virtual light. Update on meaningful events and boundaries, avoiding recorder churn. Provide a diagnostic view that answers “why is this light on?” with separate level and color owners, expiry, inhibited keys and the next endpoint. Keep observed physical state separate from commanded targets.

Use [specific event listeners](https://developers.home-assistant.io/docs/integration_listen_events/) for members and sun. Prefer directing manual controls to the virtual entity. Track outgoing contexts, expected transition windows and tolerances. State echoes and intermediate values are not proof of manual input. On a confirmed external change, yield that member until explicit reclaim or timeout. Make uncertain detection opt-in and avoid fighting another controller. Do not have Adaptive Lighting and Lightflow both write the same bulbs.

Persist base preferences, explicit off, blackout, active durable scene identity, revision and UTC start. Reconstruct the monotonic offset on restart using elapsed wall time. Discard transient effects, re-evaluate sensor conditions, wait for availability and reconcile once. Do not replay old commands. On unload remove listeners, invalidate timers and drain owned tasks.

### Proposed automation API

Illustrative actions only. Keep motion detection, occupancy logic and doorbell triggers in HA automations. Use the same key on every motion event to extend its lease.

```yaml
- action: lightflow.request
  target:
    entity_id: light.reading_lamp
  data:
    key: hall_motion
    source: motion
    brightness_pct: 90
    ttl: 90
```

During a movie, submit a filter. Release it with `lightflow.release` and the same key. Release also works for ordinary demands.

```yaml
- action: lightflow.inhibit
  target:
    entity_id: light.reading_lamp
  data:
    key: movie
    sources: [motion]
```

A doorbell automation plays a finite preset containing its own attack, hold, release and wake policy. The preset's duration determines expiry. No delayed restore automation is needed.

```yaml
- action: lightflow.play
  target:
    entity_id: light.reading_lamp
  data:
    key: front_door
    preset: warm_double_pulse
    source: notification
```

## Delivery sequence

1. **Done in the model** — deterministic brightness loops, independent kelvin selection, simple masks, expiries, staggered levels and one-segment planning. The caller supplies active requests, normalized daylight and blocked keys.
2. **First device experiment** — one virtual lamp, one dimmer, one loop and a temporary request. Record command timing and observe actual light during mid-fade reversal, off/on and soft return. Measure whether a replacement command interrupts cleanly before tuning segment length.
3. **Multi-bulb pilot** — add ordered members, solar white, motion and bell actions. Test threshold crossings, manual off, repeated triggers, unavailable members, stale callbacks, reload and restart using a fake clock and service recorder.
4. **Color and polish** — add chromatic presets, device calibration, shared scene epochs and diagnostics. Trial across different integrations before claiming hardware compatibility.
