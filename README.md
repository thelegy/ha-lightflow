<img src="logo.svg" width="64" alt="">

# Lightflow

Lightflow combines lights and switches into a single Home Assistant lamp. It uses the bulbs’ native fades for animations. Motion and doorbell alerts can take over temporarily while the scene keeps time in the background.

**Experimental. Requires Home Assistant 2026.12.0 or later.** Fade behavior varies by device. Try the [30-second bulb trial](#run-a-30-second-bulb-trial) to check yours.

## Install and configure

1. In **Settings → Marketplace → Add from link**, enter `https://github.com/thelegy/ha-lightflow`. Choose **Add**, open **Lightflow** and select **Install**. For a manual installation instead, copy the [lightflow folder](custom_components/lightflow) into `custom_components` in your Home Assistant configuration directory.
2. Restart Home Assistant. Open **Settings → Devices & services → Integrations → Add integration** and search for **Lightflow**.
3. Choose individual lights and switches to wrap and set the shared fade and color settings. Save to create one independently controllable Lightflow light per selection. You can also save an empty hub and add lights later under **Reconfigure**.
4. On the Lightflow integration page, add a **Composite lamp**. Name it, select wrapped lights and save. Repeat to create more groups. The same wrapper can belong to several groups.

A composite is on when any member is on. Individual controls and overlapping groups follow changes to the same wrappers. Each composite can map explicit brightness commands differently. Plain on/off commands and effects use the wrappers' own behavior. Lightflow actions sent to overlapping composites in one call reach each wrapper once.

Use **Reconfigure** on a composite to edit its name, members or brightness settings. Deleting a composite leaves its wrappers intact. Remove a wrapper from its composites before deselecting it on the hub.

**Existing installations** keep their original lamp entries, settings and entity IDs. They remain independently editable. To use the new layout, add the Lightflow hub and select unused lights. A physical output cannot be controlled by both an old lamp and a hub wrapper.

**Switching from a manual installation?** Keep your lamp entries. Marketplace replaces `custom_components/lightflow` when you install, so save any local edits first. Restart Home Assistant after switching and use Marketplace for future updates.

### Physical light and switch visibility

**Hide physical lights and switches** is on for new lamps. Existing lamps keep their current visibility until you enable it under **Reconfigure**. Lightflow can hide only members in Home Assistant’s entity registry.

**Assign each wrapper to its area** so room controls reach it. Home Assistant skips [hidden entities](https://www.home-assistant.io/docs/configuration/customizing-entities/#hidden-entities) on automatic dashboards and in commands targeting areas, devices or labels.

You can still target a member by entity ID. Existing cards and automations that target it directly keep working, and existing voice assistant exposure stays unchanged. To show one member, turn on **Visible** in its entity settings. Turning off the checkbox, removing a member or deleting the lamp restores only the entities Lightflow hid.

### Brightness per light or switch

New dimmers follow the lamp **1:1**. At 40% brightness every dimmer gets 40%, regardless of selection order. Switches and on/off lights turn on at any positive brightness by default.

To change this for a composite, enable **Customize brightness per member**, select a member and enter percentages. Repeat for any others, then choose **Save lamp**.

- **Dimmer** — Set where it starts, where it reaches maximum and how bright that maximum is. For example, a range of 20–80% with a 60% maximum gives 0% at 20%, 30% at 50% and 60% from 80% upward. To tame a bright bulb, change just its maximum.
- **Switch or on/off light** — Set **Switch on at** to 60% to turn it on at 60% and above, and off below that. During a ten-second fade from off to full, it turns on six seconds in. A threshold of 0% still turns off when the lamp is off.

**Upgrading an existing lamp?** Lightflow preserves its old staggering and calibration. For 1:1 dimming, choose **Reconfigure → Customize brightness per light or switch → Reset all to defaults → Save lamp**. Saving a new range on a member marked “legacy curve” replaces that member’s old overlap curve.

### Which members animate?

Only dimmers with native transitions play scenes and notification pulses. Other members keep their steady setting, even with notification wake enabled. They still follow manual commands, motion and blackout. During a scene, motion can override the previous steady setting until it expires. A dimmer without transitions jumps straight to a manual fade’s destination and adjusts its color when the steady target changes.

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

If you control a light or switch directly in Home Assistant, Lightflow yields that member until the next virtual light command. Blackout still takes priority. External remotes may omit the Home Assistant user ID that Lightflow uses to recognize a manual change.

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
- Test off and on mid-fade, then add the remaining members and check their brightness settings. A member that goes offline rejoins when available.
- Use **Download diagnostics** on the Lightflow entry to investigate unexpected behavior. After a restart, Lightflow restores the dashboard target, looping scene and untimed blackouts. Automations should reapply other requests and inhibitors if they are still needed.

### Missing integration icon

Open **Settings → Devices & services → Integrations** in a private browser window.

- If the icon appears there, leave the Lightflow card visible in your usual browser for a few seconds and reload. Home Assistant can [show a cached placeholder while fetching the new icon](https://github.com/home-assistant/frontend/blob/20261125.5/src/entrypoints/service-worker.ts#L107-L125).
- If both windows show the placeholder, check `integration_manifest.version` in the Lightflow entry’s diagnostics. Version 0.1.1 introduced `custom_components/lightflow/brand/icon.png`. If the version is older or the file is missing, copy the complete integration folder into the active configuration directory and restart Home Assistant.

[Contributing and development](CONTRIBUTING.md) · [Install the latest development build](CONTRIBUTING.md#install-main-and-restart-home-assistant)
