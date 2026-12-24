# Write a Lightflow animation

Copy this directory into your editor. Run `npm ci` and `npm run check` with Node.js 24 to check all collections locally. The [declarations](lightflow.d.ts) provide autocomplete without Home Assistant. Only copy your collection's `.ts` file to the `lightflow` directory under the Home Assistant configuration directory. The host strips types when playback starts. It doesn't run a type checker.

Save this as `dawn.ts` and choose **dawn/sunrise** in the lamp’s **Effect** menu, or [play it](../README.md#write-your-own-animations) with collection `dawn` and animation `sunrise`. Lightflow evaluates the top level of the file during discovery and again at playback. Keep IDs stable and put the animation logic inside `run`.

```ts
import { animation, fade, hold, kelvin, light } from "lightflow/v1"

animation({
  id: "sunrise",
  name: "Sunrise",
  *run() {
    yield fade({ brightness: 5, color: kelvin(2000) }, 2)
    yield hold(1)
    yield light({
      brightness: fade(90, 60),
      color: fade(kelvin(4000), 30),
    })
  },
})
```

The two channels in `light` start together. After 30 seconds the light should be at 4000 K and halfway from 5% to 90% brightness. Lightflow can send that combined target as one native transition, then finish the brightness fade over the remaining 30 seconds.

## Lists and generator factories

An `Animation<A>` can be a plain value of type `A`, an instruction, a list of animations, or a synchronous generator function. The entry point produces light targets. Inside `light`, brightness takes numbers and color takes colors.

- `{ brightness: 20 }` sets brightness immediately. A plain value takes zero virtual seconds.
- `fade({ brightness: 80 }, 3)` takes three seconds from the previous brightness. The first fade can start from the lamp's estimated scene state.
- `hold(2)` keeps the current state for two seconds. Omitted channels keep running.
- `[fade(80, 3), hold(2), fade(20, 5)]` plays in sequence. Lists can contain other lists.
- `repeat(sequence, 3)` plays the sequence three times. A count of zero skips it. Omit the count to repeat forever. Each infinite cycle must advance virtual time.
- `light({ brightness: breathe, color: rainbow })` runs both channels together. A finished input keeps its final value until the longest input ends. An infinite input keeps the composition running.

A generator can yield any of these. Pass a generator function as `yield child` so Lightflow can start it fresh each time. The parent resumes when the child ends. Calling `child()` yourself creates a single-use iterator. For a generator with arguments, use `() => child(5)`. An ordinary helper that returns a list can be called directly. Pass a function to build a fresh list each time, as in `repeat(() => [fade(Math.random() * 100, 2), hold(1)])`.

When the entry point ends, Lightflow frees the worker's playback state. The final target stays active until the scene is released or replaced.

## Reading the clock

Import `now` from `lightflow/v1` inside your collection. It reads the same virtual clock as `run({ now })`. Each branch sees the time of its current step, even when other branches wake more frequently.

```ts
import { animation, fade, hold, hs, now, repeat } from "lightflow/v1"

function* sweep() {
  yield hold(2)
  yield fade({ color: hs(now() * 6) }, 3)
}

animation({
  id: "sweeps",
  name: "Three sweeps",
  run: () => repeat(sweep, 3),
})
```

On a fresh run, `now()` reads 2, 7 and 12 seconds. A call in a list literal runs when you build the list. Put the call inside a generator to read the clock after a hold or on each repetition. Lightflow plans ahead, so the clock can be ahead of what the physical lamp is displaying.

## Mixing animations

```ts
import { animation, fade, hold, light, mix } from "lightflow/v1"

const flare = [0, hold(5), fade(1, 0.2), fade(0, 0.8)]

animation({
  id: "flash",
  name: "Flash",
  run: () => [
    { brightness: 20 },
    light({ brightness: mix(fade(60, 30), 100, flare) }),
  ],
})
```

The background rises from 20% to 60% over 30 seconds. At five seconds the weight starts rising toward 1 and the lamp flares to full brightness. At six seconds the weight returns to 0 and stays there. The lamp rejoins the background at 28% and finishes its rise over the remaining 24 seconds.

`mix(a, b, weight)` (also called `lerp`) accepts two numbers, colors or light targets. Any input can itself be an animation. Weight 0 selects `a` and 1 selects `b`. Weights start at 0 and are limited to that range. Use `min`, `max` and `clamp` to combine numeric animations. Color constructors take concrete numbers. Lightflow estimates intermediate colors during playback and approximates curved paths with a limited number of native transitions.

See [sparkle.ts](sparkle.ts) for random flares on one lamp at a time and [ocean.ts](ocean.ts) for staggered waves. An ordinary animation runs once for the selection. Use `distribute(index => ...)` to build an independent animation for each lamp. Lists and generator functions can be shared across lamps. Each use gets an independent playback position.

## SDK v1

- Use one file per collection, up to 64 KiB. Filename stems accept 1–80 letters A–Z or a–z, digits, hyphens and underscores. Use 1–128 printable characters for each ID with no leading or trailing spaces. Each file can register multiple unique IDs and share helpers, as in [ocean.ts](ocean.ts). Use erasable TypeScript and explicit type imports. Only `lightflow/v1` is available. The module path selects the API version. The optional definition `version` describes your own animation.
- Brightness is 0–100 percent, with 0 off. Use `hs`, `xy`, `kelvin` or `rgb` for color. RGB normalizes intensity away. Black has no chromaticity, so use brightness 0.
- `members` is the selection size. Member indices start at zero and follow composite order. Multiple target entities are sorted by entity ID and the first occurrence of each wrapper wins, including its brightness mapping. Each legacy standalone lamp counts as one member. Coordinated identical fades can use a Zigbee group.
- `Math.random()` starts a fresh sequence per run. To reproduce it, pass the same `seed` text to `lightflow.animate` or reuse the seed from the debug log. All branches draw from one sequence in execution order. Keep registration IDs stable because discovery runs separately.
- `log(...values)` writes debug messages during planning, which may run ahead of playback. Standard math, `wrap` and `remap` are available. No real clock, timers, network, Home Assistant state or filesystem APIs are provided.
- Use long native fades. Playback coalesces fast changes, with at least 50 ms between dispatches per run. Holds and fades accept 0–86400 seconds. Each planning window allows up to 512 cues, 1024 scheduler steps and 4096 instructions. Above 1×, the planning window shortens to keep the same virtual time budget. Loops must advance virtual time. Excessive work, runaway code and invalid targets can stop a run.
- Dashboard off, higher priorities and direct bulb control can mask output while time advances. Custom animations stop on reload or restart. Only install collections you trust. Animations can control real lights, including rapid brightness changes.
