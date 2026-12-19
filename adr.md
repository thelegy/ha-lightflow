# Lightflow decisions

These decisions describe the first Home Assistant release. See the [runtime design](ARCHITECTURE.md) for formulas and code locations.

## One integration entry owns one ordered set of lights

Each virtual lamp has a stable light entity. Setup rejects shared members and visible groups. Multiple independent controllers would otherwise send conflicting fades to the same hardware. The member order is meaningful, so an ordinary unordered HA group would lose information. Target several virtual lights together for room-wide commands.

Lightflow registers as a local, calculated service. Home Assistant’s Integrations screen exposes entry-level Reconfigure and diagnostics together. A helper would need a separate Options flow to edit settings from the Helpers screen. Sharing the setup and edit form keeps ownership checks and calibration consistent.

## Keep requests on a clock

A saved state can be stale by the time an alert ends. A scene might have advanced, motion might have expired, or an inhibitor might have been lifted. We retain typed requests, sample them against a monotonic clock and choose brightness and color independently. Motion can therefore increase brightness while a hue animation continues. A fixed priority order keeps the behavior of common automations predictable.

A lamp has one looping scene. Selecting a different loop replaces it. Temporary effects run above it and expire. A single action targeting several lamps gives them one start time. This avoids a separate scene coordinator and keeps each lamp independently controllable.

## Use native transitions and a bounded return fade

Sending frames from Home Assistant makes smoothness depend on the network and event loop. Lightflow sends one target per changed bulb and wakes at the next decision point. A duration limit bounds the length of commands on hardware that handles interruptions poorly. It cannot guarantee that a bulb actually interrupts a fade.

After an override, a short join aims at the future scene value when the bulb will arrive. This keeps the original tempo. An immediate join is also available. A late callback skips elapsed cues so delayed commands cannot accumulate.

The dashboard reports the target of an explicit manual fade. Home Assistant computes brightness steps from the published value, so reporting the starting value on a slow fade from off can cause a small dimming request to switch the lamp off. Automated scenes report their clock-based level at decision points.

## Forecast daylight at each fade endpoint

Sun updates can be minutes apart. Applying each reading immediately makes the color change in steps. We use the solar calculation already available in Home Assistant to aim native transitions at the expected color. Scenes retain their timing and steady lamps reuse the same timer. A five-minute ceiling on daylight-only fades limits error as the sun changes speed. The lamp's shorter hardware limit still takes precedence.

## Make the common lamp easy to configure

Equal-output bulbs dim sequentially by default. Relative output and overlap are optional adjustments for fixtures with different bulbs or visible gaps in brightness. Reconfiguration associates ratings with entity IDs, so dragging a bulb leaves its rating attached. Each bulb retains its position when another goes offline. Redistributing power would unexpectedly brighten the remaining bulbs.

The virtual lamp offers the union of supported color modes. A fixed-white member can participate in dimming without hiding the color controls for its neighbors. The output adapter clamps each tunable bulb to its own Kelvin range and leaves color conversion to Home Assistant.

## Keep the selected color as the lamp's base

A manual color, scene or notification sets a base color. The dashboard and restart data retain it so that moving the sun or reloading a lamp cannot apply the same shift twice. We adjust the planned composite target once before splitting brightness across bulbs. A partially lit bulb then has the same intended tint as its fully lit neighbor.

Daylight shifts white temperatures by a common offset in reciprocal kelvin. This keeps different white choices distinct as daylight fades. For colored light, relative RGB channel gains let us change the balance without adding an orange layer to saturated colors or changing the brightness plan.

Daylight and dimming are independent per lamp. A user may want an evening shift while keeping the same tint across brightness levels. Dimming mimics an incandescent bulb for whites. Weighting it by the square of the unsaturated fraction reduces the effect to a quarter at half saturation and removes it for fully saturated colors. We use the original saturation so daylight cannot change how strongly dimming applies.

## Observe first and respect direct control

Setup observes the existing brightness until a request takes control. A fresh install must be safe in a room that's already lit. A direct Home Assistant user change yields that bulb until the next virtual light command. Blackout takes precedence. Treating every state report as a takeover would mistake normal fade feedback for a user override. Changes without a user context are inherently ambiguous.

## Restore intent across restarts

Home Assistant's restore-state support already follows an entity through unload and restart. Lightflow saves the baseline, last dashboard target, explicit off, untimed blackouts and a scene start timestamp. Wall time bridges restarts and the monotonic clock resumes playback. Motion, alerts and inhibitors depend on live conditions, so automations should reassert them if still appropriate.

## Keep sensors and event rules in Home Assistant

Home Assistant automations already know when motion, a doorbell or movie mode is active. Four targeted actions let those automations submit, play, inhibit and release requests. The integration owns timing and recovery. No second automation language, custom dashboard or sensor polling loop is needed.
