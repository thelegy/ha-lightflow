# Write a Lightflow animation

Copy this directory into your editor. Run `npm ci` and `npm run check` with Node.js 24 to check all collections locally. The [declarations](lightflow.d.ts) provide autocomplete without Home Assistant. Only copy your collection's `.ts` file to the `lightflow` directory under the Home Assistant configuration directory. The host strips types when playback starts. It doesn't run a type checker.

Save this as `dawn.ts` and choose **dawn/sunrise** in the lamp’s **Effect** menu, or [play it](../README.md#write-your-own-animations) with collection `dawn` and animation `sunrise`. Lightflow evaluates the top level of the file during discovery and again at playback. Keep IDs stable and put the animation logic inside `run`.

```ts
import { animation, kelvin } from "lightflow/v1"

animation({
  id: "sunrise",
  name: "Sunrise",
  async run({ light, wait }) {
    await light.fade({ brightness: 5, color: kelvin(2000) }, 2)
    await wait(1)
    await Promise.all([
      light.fade({ brightness: 90 }, 60),
      light.fade({ color: kelvin(4000) }, 30),
    ])
  },
})
```

The two fades in `Promise.all` start together. After 30 seconds the light should be at 4000 K and halfway from 5% to 90% brightness. On a dimmer supporting both properties, Lightflow can send that combined target as one 30-second transition, then finish the brightness fade over the remaining 30 seconds.

## SDK v1

- Use one file per collection, up to 64 KiB. Filename stems accept 1–80 letters A–Z or a–z, digits, hyphens and underscores. Use 1–128 printable characters for each ID with no leading or trailing spaces. Each file can register multiple unique IDs and share helpers, as in [ocean.ts](ocean.ts). Use erasable TypeScript and explicit type imports. Only `lightflow/v1` is available. The module path selects the API version. The optional definition `version` describes your own animation.
- `light.fade(target, seconds)` advances the calling branch by that many virtual seconds. Omit the duration for an immediate change. Brightness is 0–100 percent, with 0 off. Use `hs`, `xy`, `kelvin` or `rgb` for color. RGB normalizes intensity away. Black has no chromaticity, so use brightness 0. An omitted channel continues its current fade. A later write to the same channel replaces it without changing when the original promise resolves.
- `light` targets all selected dimmers with native fades. `light.members` follows composite order. Multiple target entities are sorted by entity ID and the first occurrence of each wrapper wins, including its brightness mapping. Each legacy standalone lamp counts as one member. Coordinated identical fades can use a Zigbee group. Staggered changes may need individual commands.
- `now()` returns elapsed virtual seconds. `wait(seconds)` suspends one branch. Use ordinary promises, including `Promise.all`. Losing `Promise.race` branches continue until the entry point finishes. Returning ends planning, discards pending callbacks and lets issued fades finish. Release the key to remove the final target. Custom animations stop on reload or restart. Dashboard off, higher priorities and direct bulb control can mask output while time advances.
- Standard math including `Math.random()` is available, plus `clamp`, `wrap`, `lerp` and `remap`. `log(...values)` writes debug messages during planning, which may run ahead of playback. No real clock, timers, network, Home Assistant state or filesystem APIs are provided. Editor suggestions for standard JS globals can include unavailable APIs such as Date.
- Use long native fades. Playback coalesces fast changes, with at least 50 ms between dispatches per run. Waits and fades accept 0–86400 seconds. Each planning window allows up to 512 fades and 1024 scheduled events. Excessive work, runaway code and invalid targets can stop a run. Only install collections you trust. Animations can control real lights, including rapid brightness changes.
