<img src="logo.svg" width="64" alt="">

# Lightflow

Lightflow combines one or more dimmable lights into a single Home Assistant lamp. It uses the bulbs’ native fades for animations. Motion and doorbell alerts can take over temporarily while the scene keeps time in the background.

**Experimental. Requires Home Assistant 2026.12.0 or later.** Tested with simulated lights on 2026.12.0 and 2026.12.2. In a separate [bulb trial](#run-a-30-second-bulb-trial), one physical bulb visibly reversed an eight-second fade halfway through. Fade behavior varies by device.

## Install and configure

1. In **Settings → Marketplace → Add from link**, enter `https://github.com/thelegy/ha-lightflow`. Choose **Add**, open **Lightflow** and select **Install**. For a manual installation instead, copy the [lightflow folder](custom_components/lightflow) into `custom_components` in your Home Assistant configuration directory.
2. Restart Home Assistant. Open **Settings → Devices & services → Integrations → Add integration** and search for **Lightflow**.
3. Name the lamp and choose individual lights that are online and support brightness and transitions. Use each bulb in just one Lightflow lamp. Avoid groups and other automations that control the same bulbs directly.
4. Drag the bulbs into turn-on order and save. To edit a lamp, open **Lightflow** under Integrations and choose **⋮ → Reconfigure** on its entry.

**Switching from a manual installation?** Keep your lamp entries. Marketplace replaces `custom_components/lightflow` when you install, so save any local edits first. Restart Home Assistant after switching and use Marketplace for future updates.

The first bulb stays lit longest. At half brightness, three equal bulbs run at roughly 100%, 50% and off.

For a lamp with multiple bulbs, **Reconfigure** also lets you calibrate them. Leave **Relative light output** at 1 for equal bulbs, or enter each bulb’s lumen rating, for example 800 and 400. **Dimming overlap** ranges from 0% for sequential dimming to 100% for simultaneous dimming. After adding or renaming a physical light, save its new entity ID and reopen the form to set its rating.

### Adaptive color

The color you choose is the lamp's **base color**. The dashboard keeps showing that choice while Lightflow adjusts the physical bulbs. The same rules apply to scenes, notifications and automation requests.

- **Adjust colors with daylight** warms the lamp as the sun goes down. At full brightness, a 4000 K selection gives 4000 K by day and about 2380 K at night, subject to each bulb's limits. Without a solar elevation reading Lightflow uses the midpoint of the daylight range.
- **Warm colors when dimming** has the strongest effect on white, a smaller effect on pastels and none on fully saturated colors. At half brightness in full daylight, a 4000 K selection gives about 3000 K.

With daylight enabled, a steady lamp fades toward the predicted color for the next minute. **Maximum fade duration** sets the interval, up to five minutes. Lightflow skips the fade when no lit bulb can show a change. During an animation, each segment already targets the sun angle expected at its end. Manual changes take effect first, then daylight tracking continues.

Both settings are on for new lamps. When upgrading from 0.1.x, both inherit your previous daylight setting. Change them independently under **Reconfigure**. Disabling both sends explicit colors unchanged within each bulb's capabilities. Without a selected color the lamp can retain its existing white.

## Control the lamp

Use the new `light` entity for power, brightness, color and transitions. Select **breathe** for a minute-long loop from 20% to 80% and back, or **spectrum** to add cycling hues. Selecting the **off** effect stops the loop at the current brightness. Switching the lamp off keeps it dark until you turn it back on, even if motion fires.

When you set a manual fade, the dashboard shows the requested brightness immediately. A brightness step during the fade uses that destination. A color change without its own transition follows the remaining fade time.

Lightflow resolves brightness and color separately. From highest priority to lowest, the sources are blackout, notification, manual control, motion, scene and the initial lamp state. A brightness-only motion request can leave a scene’s colors running. When motion should take over again after a dashboard edit, release the `manual` key.

If you control a member bulb directly in Home Assistant, Lightflow yields that bulb until the next virtual light command. Blackout still takes priority. External remotes may omit the Home Assistant user ID that Lightflow uses to recognize a manual change.

## Automations

Target the virtual lamp. Give each behavior a distinct `key` and reuse it to update or release that behavior. Reserve `base`, `manual` and `scene` for Lightflow. For standard `light.turn_on` and `light.turn_off` actions, avoid targeting both the virtual lamp and its physical bulbs in the same call.

| Action | Behavior |
| --- | --- |
| `lightflow.play` | Start or replace the loop with `breathe` or `spectrum`. Target multiple lamps in one call to synchronize them. The two-second `warm_double_pulse` notification skips dark lamps unless `wake: true`. Blackout always wins. |
| `lightflow.request` | Set `brightness_pct`, `color_temp_kelvin` or both. The default source is `motion`, with a 90-second timeout. Repeating the request renews it. Sources `manual` and `blackout` last until released unless you supply `ttl` in seconds. Blackout needs only a key and source. |
| `lightflow.inhibit` | Suppress one or more sources from `motion`, `scene` and `notification`. Hidden requests continue to age. |
| `lightflow.release` | Remove the request, loop or inhibitor with the given key. |

### Try an interruption

Paste this into a new Home Assistant script’s YAML editor. Replace `light.study` with your lamp and turn it on before running the script.

```yaml
alias: Lightflow interruption demo
sequence:
  - action: lightflow.play
    target: {entity_id: light.study}
    data: {key: evening, preset: breathe}
  - delay: 18
  - action: lightflow.request
    target: {entity_id: light.study}
    data: {key: hall_motion, brightness_pct: 90, ttl: 7}
  - delay: 1
  - action: lightflow.inhibit
    target: {entity_id: light.study}
    data: {key: movie, sources: [motion]}
  - delay: 1
  - action: lightflow.release
    target: {entity_id: light.study}
    data: {key: movie}
  - delay: 4
  - action: lightflow.play
    target: {entity_id: light.study}
    data: {key: doorbell, preset: warm_double_pulse}
```

Motion expires at second 25 during the doorbell pulse. At second 26 the scene is at **72%**. With the default **Return fade duration** of 0.5 seconds, the lamp aims for **73% at second 26.5** and continues toward 80% at second 30. The loop keeps playing until you stop or replace it.

## Run a 30-second bulb trial

This optional check uses Home Assistant's built-in light actions. You can run it before installing Lightflow. It changes brightness only. **Watch two rises. The second should be cut short by a quick drop.** You can compare the peaks without a stopwatch.

1. Pick **one physical dimmable bulb** that is already on at a steady level. Avoid groups, virtual lamps and bulbs currently controlled by an automation. Note its brightness so you can restore it if the script stops early.
2. Under **Settings → Automations & scenes → Scripts**, create a new empty script. Open **⋮ → Edit in YAML** and paste the [bulb trial](examples/bulb-trial.yaml).
3. Replace `light.your_test_bulb` with that bulb's entity ID. Save and run the script once while watching the bulb. Home Assistant may display a fade's destination immediately.

| Time | What to watch for |
| --- | --- |
| 0–2 s | The bulb settles at 10%. |
| 2–12 s | The first rise takes 8 seconds to reach 90%, then holds for 2 seconds. |
| 12–14 s | It drops back to 10% and pauses. |
| 14–18 s | The second rise starts at the same speed. |
| **18–19 s** | **Halfway through the rise, the bulb should dim back to 10% in one second.** |
| 19–26 s | It stays dim. |
| 26–30 s | It fades back to the original brightness. |

If the second rise reaches the same peak as the first, the bulb may queue or ignore the interruption. Try a shorter **Maximum fade duration** in Lightflow. If both rises are instant jumps, check whether the bulb and its Home Assistant integration support transitions. If you stop the script or it fails, restore the noted brightness manually.

The script trace includes `reported_full`, `reported_before_reversal` and `reported_after_reversal` on Home Assistant’s 1–255 scale. **A visibly shorter second rise counts as a pass even if the first two readings both show 230.** Some devices report the 90% target as soon as the fade starts.

## Check Lightflow after installation

- Try one bulb first. Watch for a smooth reversal at the peak and a clean interruption when motion starts. If the bulb queues or ignores commands, shorten **Maximum fade duration** from its 60-second default.
- Test off and on mid-fade, then add the remaining bulbs and check their order. A bulb that goes offline keeps its place and rejoins when available.
- Use **Download diagnostics** on the Lightflow entry to investigate unexpected behavior. After a restart, Lightflow restores the dashboard target, looping scene and untimed blackouts. Automations should reapply other requests and inhibitors if they are still needed.

### Missing integration icon

Open **Settings → Devices & services → Integrations** in a private browser window.

- If the icon appears there, leave the Lightflow card visible in your usual browser for a few seconds and reload. Home Assistant can [show a cached placeholder while fetching the new icon](https://github.com/home-assistant/frontend/blob/20261125.5/src/entrypoints/service-worker.ts#L107-L125).
- If both windows show the placeholder, check `integration_manifest.version` in the Lightflow entry’s diagnostics. Version 0.1.1 introduced `custom_components/lightflow/brand/icon.png`. If the version is older or the file is missing, copy the complete integration folder into the active configuration directory and restart Home Assistant.

## Development

Run `./test` with [uv](https://docs.astral.sh/uv/) installed. Use `./test tests/test_actions.py` for the interruption scenario. No physical lights are needed.

[Architecture](ARCHITECTURE.md) · [Decision records](adr.md)
