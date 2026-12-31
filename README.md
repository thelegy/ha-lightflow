<img src="logo.svg" width="64" alt="">

# Lightflow

Lightflow combines lights and switches into a single Home Assistant lamp. It uses the bulbs’ native fades for animations. Motion and doorbell alerts can take over temporarily while the scene keeps time in the background.

**Experimental. Requires Home Assistant 2026.12.0 or later.** Fade behavior varies by device.

## Install and configure

1. In **Settings → Marketplace → Add from link**, enter `https://github.com/thelegy/ha-lightflow`. Choose **Add**, open **Lightflow** and select **Install**. For a manual installation instead, copy the [lightflow folder](custom_components/lightflow) into `custom_components` in your Home Assistant configuration directory.
2. Restart Home Assistant. Open **Settings → Devices & services → Integrations → Add integration** and search for **Lightflow**.
3. Choose individual lights and switches to wrap and set the shared fade and color settings. Save to create one independently controllable Lightflow light per selection. You can also save an empty hub and add lights later under **Reconfigure**.
4. On the Lightflow integration page, add a **Composite lamp**. Name it, select wrapped lights and save. Repeat to create more groups. The same wrapper can belong to several groups.

A composite is on when any member is on. Individual controls and overlapping groups follow changes to the same wrappers. Each composite can map explicit brightness commands differently. Custom animations follow those brightness mappings. Plain on/off commands and bundled effects use the wrappers' own behavior. Lightflow actions sent to overlapping composites in one call reach each wrapper once.

Use **Reconfigure** on a composite to edit its name, members or brightness settings. Deleting a composite leaves its wrappers intact. Remove a wrapper from its composites before deselecting it on the hub.

**Existing installations** keep their original lamp entries, settings and entity IDs. They remain independently editable. On upgrade, Lightflow adds an empty hub if you don’t already have one. Use **Reconfigure** on the hub to select unused lights, then **Add composite lamp** to group them. A physical output cannot be controlled by both an old lamp and a hub wrapper.

**Switching from a manual installation?** Keep your lamp entries. Marketplace replaces `custom_components/lightflow` when you install, so save any local edits first. Restart Home Assistant after switching and use Marketplace for future updates.

The installation includes the TypeScript lamp engine and QuickJS runtime. Home Assistant loads the engine on the first lamp setup. This can add a few seconds on slower hosts. No Node.js installation or build step is needed.

### Entity IDs

**Give wrappers the original light entity IDs** is on by default for new and empty hubs. If your hub already has wrappers when you upgrade, the setting starts off. Open **Reconfigure** on the hub to change it for all registered lights. Switches and lights without registry entries keep their IDs.

With the setting on, `light.desk` controls the wrapper and `light.desk_raw` controls the physical bulb. With it off, `light.desk` controls the bulb and a new wrapper gets `light.desk_lightflow`. Lightflow checks for occupied Raw IDs before saving.

Review dashboards and automations when switching. Commands sent to the original ID now go through Lightflow. Update references to previous wrapper IDs and use the Raw ID for commands that should bypass Lightflow. Turning the setting off, deselecting a light or deleting the hub restores the physical light’s original ID if it is still available.

### Physical light and switch visibility

Individual Lightflow lights appear on the same Home Assistant device as their source and inherit the device’s area unless you set their own. Assign an area manually for sources without a device, composite lamps and older standalone lamps.

The wrapper takes the device name, including any later device renames. For example, **Büro Accent 1** controls the light through Lightflow and **Büro Accent 1 Raw** controls it directly. Lightflow preserves custom entity names. Removing a wrapper clears the Raw label if you haven’t changed it.

Lightflow automatically hides registered physical lights and switches, including on upgrade if you previously turned hiding off. Home Assistant skips [hidden entities](https://www.home-assistant.io/docs/configuration/customizing-entities/#hidden-entities) on automatic dashboards and in device, area and label commands. A device-targeted `light.turn_on` sends the color through Lightflow once. For wrapped switches, change device-targeted `switch.turn_on` and `switch.turn_off` actions to the corresponding light actions or target the original switch by entity ID.

If a composite shares an area with its wrappers, an area command can reach the same bulb twice at different brightness levels. Target the composite by entity ID to use its calibration.

Existing voice assistant exposure stays unchanged. You can turn on **Visible** in the original entity’s settings, but then a device or area command may reach the same bulb twice. Removing a member or deleting the entry restores only the entities Lightflow hid.

### Zigbee2MQTT groups

Add individual bulbs to the hub and create composite lamps in Lightflow. Lightflow can reuse a matching Zigbee2MQTT group for commands without wrapping or hiding the existing group. A remote bound to that group can still operate it. Editing the Zigbee group does not change your composite lamp.

**Manage Zigbee2MQTT groups** is off by default. Turn it on in the hub to let Lightflow create, update and remove dedicated groups. **Optimize with Zigbee groups** then appears on each composite and defaults to on, including for existing composites. Turn it off to opt that lamp out of group creation. Identical sets of bulbs can share one group. Removing the last use of a dedicated group schedules its removal.

**Edit managed groups in Lightflow.** Lightflow names groups after their composite, for example `Lightflow: Lounge` or `Lightflow: Lounge (Hue)`. A number distinguishes duplicate names. A shared group keeps its original composite’s name until that composite stops using it. While a composite needs a group, Lightflow restores its membership and Hue control setting after manual edits. Removing the ownership marker stops automatic repairs. Lightflow can undo a rename when the group ID and ownership marker in the description still match. If you delete a group, Lightflow can create a replacement with the same display name and a new ID. To stop this, turn off **Optimize with Zigbee groups** on each composite using that group.

Lightflow separates bulbs by Zigbee2MQTT base topic, dimming support and native Hue control. Each set needs at least two compatible bulbs. Native Hue groups require bulbs with `hue_native_control` enabled and the Philips native cluster on their light endpoint. Multiple Zigbee2MQTT instances can share Home Assistant’s MQTT connection with separate base topics.

For example, three ceiling bulbs can receive one group command while a Wi-Fi desk lamp receives its own command. If the bulbs need different brightness, color or transition settings, or the group is unavailable, Lightflow can send individual commands instead.

Leave MQTT discovery and group light entities enabled. Lightflow hides its dedicated group lights in Home Assistant. Each group consumes a group slot on each member. Manage remote bindings and scenes in separate groups. Lightflow skips repairs if ownership is uncertain or the group has a reported remote binding or scene. Check the Home Assistant logs if group setup fails. Keep the bridge online when removing the hub, since offline or conflicting groups can require manual cleanup.

Discovery uses the retained `bridge/groups` inventory and standard Zigbee2MQTT light discovery IDs. Management also needs `bridge/state`, `bridge/info`, `bridge/devices`, group responses and permission to publish group requests. Endpoint-specific light IDs and legacy standalone Lightflow entries aren’t supported for grouping. Animation timers still run per bulb.

### Brightness per light or switch

New dimmers follow the lamp **1:1**. At 40% brightness every dimmer gets 40%, regardless of selection order. Switches and on/off lights turn on at any positive brightness by default.

To change this for a composite, enable **Customize brightness per member**, select a member and enter percentages. Repeat for any others, then choose **Save lamp**.

- **Dimmer** — Set where it starts, where it reaches maximum and how bright that maximum is. For example, a range of 20–80% with a 60% maximum gives 0% at 20%, 30% at 50% and 60% from 80% upward. To tame a bright bulb, change just its maximum.
- **Switch or on/off light** — Set **Switch on at** to 60% to turn it on at 60% and above, and off below that. During a ten-second fade from off to full, it turns on six seconds in. A threshold of 0% still turns off when the lamp is off.

**Upgrading an existing lamp?** Lightflow preserves its old staggering and calibration. For 1:1 dimming, choose **Reconfigure → Customize brightness per light or switch → Reset all to defaults → Save lamp**. Saving a new range on a member marked “legacy curve” replaces that member’s old overlap curve.

### Which members animate?

Only dimmers with native transitions play scenes and notification pulses. Other members keep their steady setting, even with notification wake enabled. They still follow manual commands, motion and blackout. During a scene, motion can override the previous steady setting until it expires. A dimmer without transitions jumps straight to a manual fade’s destination and adjusts its color when the steady target changes.

### Adaptive color

The color you choose is the lamp's **base color**. The dashboard keeps showing that choice while Lightflow adjusts the physical bulbs. Lightflow applies warmth to the lamp and the notification separately before blending them in Oklab.

- **Adjust colors with daylight** warms the lamp as the sun goes down. At full brightness, a 4000 K selection gives 4000 K by day and about 2380 K at night, subject to each bulb's limits. Without a solar elevation reading Lightflow uses the midpoint of the daylight range.
- For manual colors, **Warm colors when dimming** has the strongest effect on white, a smaller effect on pastels and none on fully saturated colors. At half brightness in full daylight, a 4000 K selection gives about 3000 K.

With daylight enabled, a steady lamp fades toward the predicted color for the next minute. **Maximum fade duration** sets the interval, up to five minutes. Lightflow skips the fade when no lit bulb can show a change. During an animation, each segment already targets the sun angle expected at its end. Manual changes take effect first, then daylight tracking continues.

Both settings are on for new lamps. When upgrading from 0.1.x, both inherit your previous daylight setting. Change them independently under **Reconfigure**. Disabling both sends explicit colors unchanged within each bulb's capabilities. Without a selected color the lamp can retain its existing white.

### Named response curves

As an administrator, open **Lightflow → Curves** in the sidebar. Name a curve, pick a preset and drag the two handles or enter coordinates from 0 to 1. **Split** adds an editable point without changing the shape. **Join next** removes a point and reshapes the two segments into one. Save up to 16 segments per curve.

After saving your first curve, open **Hub settings → Open integration** and choose **Reconfigure** on the hub. Choose a curve for either or both adjustments and enable the corresponding switch.

- **Daylight response** maps sun elevation from −6° to +30° across the horizontal axis. A lower output makes the light warmer at that elevation.
- **Dimming warmth** maps brightness from off to full. A lower output adds more warmth without changing brightness.

**Linear** keeps the original response. Editing a shared curve updates all its uses. Renaming it keeps its assignments. Switch the hub to another curve before deleting one it uses.

**Reconfigure → Advanced configuration** opens the same library as YAML. Home Assistant stores the parsed data in the hub config entry, so formatting and comments are not preserved.

```yaml
curves:
  evening:
    name: Evening
    segments:
      - [0.25, 0.1, 0.25, 1, 1, 1]
```

Keep each ID (here, `evening`) stable when renaming a curve. Each segment lists the x and y coordinates of two handles followed by its endpoint. Start at (0, 0), keep each handle within its segment’s horizontal span and finish at (1, 1). Save and reopen the form to select newly added curves.

[Curve editor](docs/curves.png) · [Hub configuration](docs/hub.png)

## Control the lamp

Use the new `light` entity for power, brightness, color and transitions. Select **breathe** for a minute-long loop from 20% to 80% of the virtual lamp’s brightness and back, or **spectrum** to add cycling hues. At 50% brightness, **breathe** varies the physical lamp between 10% and 40%.

During playback the virtual lamp keeps your selected color. Its brightness slider scales the animation without restarting it. The same brightness applies to later effects and steady colors. On a composite, moving the slider during playback adjusts only the members playing an effect. Motion and blackout can still take priority. Starting an effect from off uses the remembered brightness.

Choose **Off** in the effect picker to return to the selected color at the current brightness. For example, if you dim an effect from 80% to 20%, the lamp stays at 20% when you stop it. An effect started from off returns to off if you leave the brightness alone. If you also choose a color in the same turn-on command, a dark lamp comes on at its remembered brightness. Switching the virtual lamp off cancels the effect and keeps the lamp dark until you turn it back on, even if motion fires.

Set **Default transition duration** under **Reconfigure** to choose the fade time for power, brightness, color and animation changes. It defaults to 1 second. A command’s `transition` overrides this setting, including `transition: 0` for an immediate change.

Selecting an animation starts its clock immediately. The lamp blends from its current color into the moving animation. Set `transition` in seconds on `light.turn_on` with an effect, `lightflow.animate` or `lightflow.play` with a scene. **Return fade duration** controls how quickly an interrupted lamp rejoins playback. Notification pulses keep their own timing. If a motion request expires during a pulse, the return fade runs underneath it.

A doorbell pulse blends warm white into whatever the lamp is playing, including a steady color. Your edits take effect underneath it. For example, start at 30% warm white and select 60% blue one second into the pulse. The dashboard shows the new setting immediately. With a one-second transition, the pulse lands on 60% blue at second two.

When you set a manual fade, the dashboard shows the requested brightness immediately. A brightness step during the fade uses that destination. A color change during a fade keeps the brightness destination and uses the new command’s duration.

Lightflow resolves brightness and color separately. From highest priority to lowest, the sources are blackout, notification, manual control, motion, scene and the initial lamp state. A brightness-only motion request can leave a scene’s colors running. When motion should take over again after a dashboard edit, release the `manual` key.

If you control a light or switch directly in Home Assistant, Lightflow yields that member until the next virtual light command. Blackout still takes priority. External remotes may omit the Home Assistant user ID that Lightflow uses to recognize a manual change.

## Preview an animation

Open **Lightflow → Simulator** and choose an animation. Each time you open the tab, the panel lists the examples and all animations Lightflow has discovered in Home Assistant. Playback runs in your browser and sends no commands to real lights. Restart fetches the latest source for an installed animation.

To run the simulator without Home Assistant, serve the packaged files from the repository root with `python3 -m http.server 8000 --bind 127.0.0.1 --directory custom_components/lightflow/dist` and open [the standalone simulator](http://127.0.0.1:8000/simulator.html). No build is required.

On the standalone page, choose **Open files** to load one or more local [Lightflow collections](animations/README.md) (`.ts` or `.js`, up to 64 KiB each). The first animation starts automatically. Pick others under **Local files**. Reopen an edited file to replace its entries. Files stay in memory in this tab and disappear on reload.

The simulator runs collections in QuickJS WebAssembly in a web worker. It uses the same packaged controller as Home Assistant for six virtual lamps, each with one xy bulb and adaptive adjustments off. The display follows the resulting xy and brightness fades. Actual bulbs may differ in gamut, calibration and timing.

## Write your own animations

Collections import `lightflow/v1`. Each animation describes a sequence of Oklab colors, with intensity built in. Lightflow converts those curves to native transitions for each lamp. Use `sequence(a, b)` to play two animations in order, `loop(a, b)` to repeat them, or `[a, b]` to play them on alternating lamps.

1. Create a `lightflow` folder next to Home Assistant’s `configuration.yaml`. Copy [ocean.ts](animations/ocean.ts) into it, usually at `/config/lightflow/ocean.ts`.
2. Open a Lightflow lamp with at least one dimmer that supports native transitions. In **Effect**, choose **ocean/wave** for a staggered wave across the members or **ocean/tide** to fade them together. Choose **Off** to stop.
3. Add, edit or remove `.ts` files in that folder at any time. Lightflow checks for changes every five seconds. Each effect uses the filename without `.ts` and the registered ID, so two files can safely use the same ID. Edits take effect the next time you start playback.

Discovery evaluates each changed collection in the isolated worker to read its registrations. Only install files you trust. If a collection fails to load, check the Home Assistant logs and correct the file. The first scan or playback can take a few extra seconds while the worker starts.

To set a speed or release an animation by key, use **Developer tools → Actions** with your own Lightflow entity.

```yaml
action: lightflow.animate
target:
  entity_id: light.living_room
data:
  key: evening
  collection: ocean
  animation: wave
  speed: 1
  transition: 2
```

For an example of a shared background with a flash on one random lamp, copy [aurora.ts](animations/aurora.ts) into the same folder and select **aurora/sparkle**.

Use [the TypeScript starter project](animations/README.md) to write and type-check your own collections. Lightflow plans a few seconds ahead as each animation runs. A script can loop or finish and hold its final target until released. Custom animations stop on reload or restart. The bundled [breathe and spectrum animations](custom_components/lightflow/animations/presets.ts) resume in phase.

To stop playback and release the scene, target the same lamp with the same key.

```yaml
action: lightflow.release
target:
  entity_id: light.living_room
data:
  key: evening
```

## Automations

Target the virtual lamp. Give each behavior a distinct `key` and reuse it to update or release that behavior. Reserve `base`, `manual` and `scene` for Lightflow. For standard `light.turn_on` and `light.turn_off` actions, avoid targeting both the virtual lamp and its physical bulbs in the same call.

| Action | Behavior |
| --- | --- |
| `lightflow.animate` | Play a local TypeScript collection by filename stem and animation ID. Optional `speed` ranges from 0.1 to 10. |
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

Motion expires at second 25 during the doorbell pulse. At second 26 the pulse fades directly into the scene at about **69%** of the virtual lamp’s brightness. The scene reaches 80% at second 30. The loop keeps playing until you stop or replace it.

## Check Lightflow after installation

- Try one bulb first. Watch for a smooth reversal at the peak and a clean interruption when motion starts. If the bulb queues or ignores commands, shorten **Maximum fade duration** from its 60-second default.
- Test off and on mid-fade, then add the remaining members and check their brightness settings. A member that goes offline rejoins when available.
- Use **Download diagnostics** on the Lightflow entry to investigate unexpected behavior. After a restart, Lightflow restores the dashboard target, looping scene and untimed blackouts. Automations should reapply other requests and inhibitors if they are still needed.

### Missing integration icon

Open **Settings → Devices & services → Integrations** in a private browser window.

- If the icon appears there, leave the Lightflow card visible in your usual browser for a few seconds and reload. Home Assistant can [show a cached placeholder while fetching the new icon](https://github.com/home-assistant/frontend/blob/20261125.5/src/entrypoints/service-worker.ts#L107-L125).
- If both windows show the placeholder, check `integration_manifest.version` in the Lightflow entry’s diagnostics. Version 0.1.1 introduced `custom_components/lightflow/brand/icon.png`. If the version is older or the file is missing, copy the complete integration folder into the active configuration directory and restart Home Assistant.

[Contributing and development](CONTRIBUTING.md) · [Install the latest development build](CONTRIBUTING.md#install-main-and-restart-home-assistant)
