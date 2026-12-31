# Lightflow decisions

See the [runtime design](ARCHITECTURE.md) for formulas and code locations.

## One integration entry owns one set of lights and switches

Each virtual lamp has a stable light entity. Setup rejects shared members and visible groups. Multiple independent controllers would otherwise send conflicting commands to the same hardware. Switches can join directly so a switched lamp needs no conversion helper. Target several virtual lights together for room-wide commands.

Lightflow registers as a local, calculated service. Home Assistant’s Integrations screen exposes entry-level Reconfigure and diagnostics together. A helper would need a separate Options flow to edit settings from the Helpers screen. Sharing the setup and edit form keeps ownership checks and calibration consistent.

## Hide physical members through Home Assistant

An area command can reach both a virtual lamp and its physical members, bypassing calibration or interrupting a fade. Each individual wrapper links to its source device so device and area commands reach it. Lightflow automatically hides registered sources to avoid sending the same command directly to the hardware as well. Composites and legacy lamps stay independent of any one device.

Home Assistant records that an integration hid an entity without identifying which integration. Lightflow tracks the members it hid so it can undo its own changes and preserve existing visibility choices. A user can make a member visible again without losing that exception on reload.

## Keep requests on a clock

A saved state can be stale by the time an alert ends. A scene might have advanced, motion might have expired, or an inhibitor might have been lifted. We retain typed requests, sample them against a monotonic clock and choose brightness and color independently. Motion can therefore increase brightness while a hue animation continues. A fixed priority order keeps the behavior of common automations predictable.

A lamp has one looping scene. Selecting a different loop replaces it. Temporary effects run above it and expire. A single action targeting several lamps gives them one start time. This avoids a separate scene coordinator and keeps each lamp independently controllable.

## Use native transitions and a bounded return fade

Sending frames from Home Assistant makes smoothness depend on the network and event loop. Lightflow sends one target per changed bulb and wakes at the next decision point. A duration limit bounds the length of commands on hardware that handles interruptions poorly. It cannot guarantee that a bulb actually interrupts a fade.

After an override, a short join aims at the future scene value when the bulb will arrive. This keeps the original tempo. An immediate join is also available. A late callback skips elapsed cues so delayed commands cannot accumulate.

The dashboard reports the target of an explicit manual fade. Home Assistant computes brightness steps from the published value, so reporting the starting value on a slow fade from off can cause a small dimming request to switch the lamp off. Scene frames drive only the physical outputs. Keeping the input independent lets a release reveal the selection even after scene replacement or reload.

## Forecast daylight at each fade endpoint

Sun updates can be minutes apart. Applying each reading immediately makes the color change in steps. We use the solar calculation already available in Home Assistant to aim native transitions at the expected color. Scenes retain their timing and steady lamps reuse the same timer. A five-minute ceiling on daylight-only fades limits error as the sun changes speed. The lamp's shorter hardware limit still takes precedence.

## Make staggering optional

Most fixtures should dim together. New dimmers follow lamp brightness one-to-one. Optional start, end and maximum percentages let users stagger lamps or cap a brighter bulb with three fields. A switch or on/off light needs only a threshold. Settings follow entity IDs so reordering or losing one member leaves the others unchanged.

Existing installations keep their behavior on upgrade. Migration converts the old weights and overlap into per-member ramps, retaining interior points where partial overlap changed the slope. Editing a migrated curve replaces it with a simple ramp. This avoids exposing a curve editor for a legacy setting.

The virtual lamp offers the union of supported color modes. A fixed-white member can participate in dimming without hiding the color controls for its neighbors. The output adapter clamps each tunable bulb to its own Kelvin range and leaves color conversion to Home Assistant.

## Animate only lights with native transitions

Stepping through scenes or pulses on a relay could cause repeated switching. A dimmer without fades would visibly jump between keyframes. Both ignore scenes and notifications, even when a pulse can wake the lamp. They still respond to steady requests, including motion and blackout. While a scene plays, the engine ranks the prior dashboard setting at base priority so motion can take over and expire normally.

A manual fade expresses a single destination. A dimmer without transitions jumps there immediately. A switch changes once when the fade crosses its threshold, so it joins at the chosen brightness. Adaptive color on a non-fading dimmer updates with steady target changes to avoid visible jumps on solar updates.

## Keep the selected color as the lamp's base

Home Assistant owns the selected color and saves it before adaptive adjustments. Scenes and notifications supply their own colors to the renderer. Moving the sun or reloading a lamp cannot apply the same shift twice. We adjust the planned composite target once before splitting brightness across bulbs. A partially lit bulb then has the same intended tint as its fully lit neighbor.

Daylight shifts white temperatures by a common offset in reciprocal kelvin. This keeps different white choices distinct as daylight fades. For colored light, relative RGB channel gains let us change the balance without adding an orange layer to saturated colors or changing the brightness plan.

Daylight and dimming are independent per lamp. A user may want an evening shift while keeping the same tint across brightness levels. Dimming mimics an incandescent bulb for whites. Weighting it by the square of the unsaturated fraction reduces the effect to a quarter at half saturation and removes it for fully saturated colors. We use the original saturation so daylight cannot change how strongly dimming applies.

## Observe first and respect direct control

Setup observes the existing brightness until a request takes control. A fresh install must be safe in a room that's already lit. A direct Home Assistant user change yields that bulb until the next virtual light command. Blackout takes precedence. Treating every state report as a takeover would mistake normal fade feedback for a user override. Changes without a user context are inherently ambiguous.

## Restore intent across restarts

Home Assistant's restore-state support already follows an entity through unload and restart. Lightflow saves the baseline, last dashboard target, explicit off, untimed blackouts and a scene start timestamp. Wall time bridges restarts and the monotonic clock resumes playback. Motion, alerts and inhibitors depend on live conditions, so automations should reassert them if still appropriate.

## Keep sensors and event rules in Home Assistant

Home Assistant automations already know when motion, a doorbell or movie mode is active. Four targeted actions let those automations submit, play, inhibit and release requests. The integration owns timing and recovery. No second automation language, custom dashboard or sensor polling loop is needed.
