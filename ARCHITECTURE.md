# Lightflow runtime

[Setup and examples](README.md) · [Decision records](adr.md)

One Home Assistant config entry creates one virtual lamp. The dashboard and automations change its requests. The physical lights receive only the resulting native transitions.

```text
light.turn_on / turn_off       lightflow.request / play / inhibit / release
                     \         /
                  ordered requests
                         |
             filter and select owners
                         |
              sample tracks and plan one native segment
                         |
 sun.sun elevation -> adjust the composite target color
                         |
             distribute across members
                         |
        adapt, deduplicate and call physical lights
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

## Timing

A looping track samples `(now - start) % duration`. Between keyframes, brightness is linear and hue travels the shorter arc around the color wheel. Finite tracks hold their final value until the request expires or is replaced.

[controller.py](custom_components/lightflow/controller.py) owns one timer per lamp. Its next endpoint is the earliest relevant keyframe, visible owner’s deadline, member ramp boundary or duration cap. The planner samples the outgoing owners at that endpoint. A held request retains its base color and level up to its expiry. The next callback resolves the new winners.

Each fade uses the predicted elevation at its endpoint. Lightflow adds the change in Astral elevation since the timestamp of the last `sun.sun` reading to that reading, using Home Assistant's configured observer. This accounts for several fades between reports. A new report informs the next segment without restarting the current one. Losing or regaining the sun source triggers an immediate recalculation.

For a steady lamp, a solar fade starts after any requested transition or return fade. It ends at the earliest of five minutes, the lamp's duration limit or the winning request's expiry. When the current and predicted colors are identical after bulb limits, the lamp waits for another event or expiry.

For the 60-second `breathe` loop, the rising half is `B(t) = 0.20 + 0.02 × t`. If an alert ends at second 26 the logical brightness is 72%. A 0.5-second return targets 73% at second 26.5, then reaches 80% in the remaining 3.5 seconds. A zero return sends the current value immediately and gives the device a separate command interval before the next fade.

Commands run concurrently across bulbs. A lock serializes updates to the lamp. Each change invalidates obsolete queued work. An already dispatched command may still reach a bulb, so the latest plan is applied after it finishes. Unload cancels the timer, removes subscriptions and drains outstanding calls.

## Brightness and color

With equal bulbs and no overlap, member `i` gets `clamp(N × B − i, 0, 1)` for lamp brightness `B` and zero-based position `i`. Splitting at each ramp boundary gives every member its own interval in a long fade. Relative output changes the share of the lamp's brightness range assigned to each bulb. Overlap allows neighboring bulbs to fade together. At 100% overlap every bulb follows the same level.

The lamp publishes the winning base color and saves durable requests before adjustments. With either adjustment enabled, a missing color defaults to 5000 K. Solar elevation maps linearly from −6° to +30° into daylight `D` between 0 and 1, using 0.5 when unavailable. The reference white is `W = 2700 + 2300 × D` kelvin. Disabling daylight sets `D = 1` and removes the sun subscription. Daylight changes never turn on an idle lamp.

For base temperature `K`, the daylight adjustment uses `1 / (1/K + 1/W − 1/5000)`. Dimming then moves this result toward 2000 K by the fraction `1 − B`, where `B` is the composite brightness at the planned fade endpoint. Warming stops at 2000 K and leaves already warmer requests alone. For the default 5000 K base this preserves the original curve `2000 + B × (700 + 2300 × D)`.

For hue and saturation, dimming moves `W` toward 2000 K by `(1 − B) × (1 − S)²`, with original saturation `S` from 0 to 1. Lightflow multiplies RGB channels by the ratios between Home Assistant's RGB estimates for this white and 5000 K, then converts back to hue and saturation. A pure RGB primary retains its hue. With dimming warmth disabled, both calculations use `B = 1` for color only.

[output.py](custom_components/lightflow/output.py) adapts each target to the member before the controller compares it with the last command. A new endpoint can interrupt an old fade even if the destination is unchanged. Lights without color support receive brightness alone. [Diagnostics](custom_components/lightflow/diagnostics.py) report winners, remaining leases, masked sources and faults by member position.

## Hardware boundary

Tests exercise the real Home Assistant runtime with simulated bulbs. They check command values, ordering and timing. A bulb's actual interpolation, command latency, ability to cancel a fade and behavior when fading to or from off need a physical trial. Start with the [30-second bulb trial](README.md#run-a-30-second-bulb-trial), then try the [Lightflow interruption demo](README.md#try-an-interruption).
