# Write a Lightflow animation

Copy this directory into your editor. Run `npm ci` and `npm run check` with Node.js 24 to check all collections locally. The [v1 declarations](lightflow.d.ts) provide autocomplete without Home Assistant. Only copy your collection's `.ts` file to the `lightflow` directory under the Home Assistant configuration directory. The host strips types when playback starts. It doesn't run a type checker.

## Start with a sequence

Save this as `fire.ts` in the configuration directory’s `lightflow` folder. Select **fire/ember** in a lamp’s effect picker, or [play it by key](../README.md#write-your-own-animations).

```ts
import { animation, curve, fade, hold, rgb, sequence, type Color } from "lightflow/v1"

const ember: Color = rgb(100 / 255, 25 / 255, 5 / 255)
const gold = rgb(1, 170 / 255, 45 / 255)

animation({
  id: "ember",
  name: "Ember",
  run: sequence(fade(ember, 1), curve([ember, gold, gold], 4), hold(1), fade(ember, 6)),
})
```

- A sequence inherits the previous endpoint. At the top level it starts at black. Use `fade(to, seconds)` for a linear fade and `hold(seconds)` to keep that value.
- `curve([control, end], seconds)` draws a quadratic Bézier curve from the inherited value to `end`. The curve bends toward `control` and need not pass through it. One entry gives a linear fade and an empty list gives a hold.
- A `Step` stores a duration and the controls after the starting point. Playback prepends each lamp’s previous endpoint to form its full Bézier curve. Only holds can have zero duration. Both `hold(0)` and `curve([], 0)` resume immediately without scheduling a curve. To change colors quickly, use a short fade.

Playback starts the clock for all lamps together. Each lamp blends from its current color into the running animation over the requested `transition` in seconds. The default is **Default transition duration** (1 second). Playback speed only changes the animation clock.

For example, a 300 ms fade from white to black with a 1 second transition reaches black at 300 ms while the animation has 30% weight. It holds black as the remaining 70% of the starting color fades out. These are Oklab mix weights, so displayed brightness can differ. Use `transition: 0` to see the opening color immediately.

**Maximum fade duration** limits each native command. A longer startup blend spans multiple commands. After an interruption the lamp rejoins the current phase using **Return fade duration** (0.5 seconds by default), capped by the remaining cue time and the maximum fade duration.

## Choose a color

Every helper returns an Oklab `Color` that includes intensity. Black is off. Hue wraps modulo 360°, so `hsb(-30)` and `hsb(330)` give the same color. Lightflow clamps RGB channels, saturation, HSL lightness, brightness and xy coordinates to 0–1. All inputs must be finite.

- `rgb(1, 0.5, 0)` gives orange. For an 8-bit sRGB color, divide each channel by 255. A channel of 0.5 corresponds to about 21% linear light.
- `hsb(210, 0.8, 0.2)` gives a hue of 210° with 80% saturation at 20% linear lamp brightness. Saturation and brightness default to 1.
- `hsl(210, 1, 0.5)` uses sRGB lightness. At 0 the result is black, at 0.5 it is fully colored, and at 1 it is white. Saturation defaults to 1 and lightness to 0.5.
- `kelvin(2700, 0.2)` gives warm white at 20% brightness. `xy(0.69, 0.3, 0.2)` uses CIE xy chromaticity at the same brightness. Both default to full brightness. After clamping, xy requires `y > 0` and `x + y ≤ 1`.
- `oklab(L, a, b)` preserves all three [Oklab](https://www.w3.org/TR/css-color-4/#specifying-oklab-oklch) coordinates. Lightflow clamps perceptual lightness `L` to 0–1 only when converting a color to lamp output. Negative and positive `a` point toward green and red respectively. Negative and positive `b` point toward blue and yellow. Both are zero for neutral grays.

Control points can lie outside the display range. For example, `from(black, curve([oklab(2, 0, 0), black], 2))` rises to white after one second and returns to black after two. The quadratic curve reaches a maximum lightness of 1 even though its middle control has lightness 2.

## Compose sequences

Use `sequence(a, b)` to run `a` followed by `b`. Use `[a, b]` to run them on alternating lamps at the same time. If you have an older v1 example that used `[a, b]` for consecutive steps, change it to `sequence(a, b)`. Replace `repeat([a, b])` with `loop(a, b)` for a continuous sequence.

```ts
import { animation, black, fade, hold, loop, rgb, sequence, type GroupSequence, type Color } from "lightflow/v1"

const blue = rgb(16 / 255, 52 / 255, 97 / 255)
const green = rgb(16 / 255, 93 / 255, 82 / 255)
const rise: GroupSequence<Color> = sequence(
  [fade(blue, 2), fade(green, 5)],
  hold(1),
  fade(black, 3),
)

animation({ id: "rise", name: "Rise together", run: rise })
animation({ id: "pair", name: "Alternating pair", run: [loop(fade(blue, 2), fade(black, 3)), fade(green, 1)] })
```

With two lamps, the first reaches blue in two seconds and holds it while the second reaches green in five. The whole selection then holds for one second and fades to black. With one lamp only the blue branch runs. With three, the third repeats the blue branch.

- A single sequence runs once for the selection. Each array entry runs independently on one lamp. Arrays must be nonempty and cannot nest. Extra entries are ignored and short arrays repeat, with a fresh generator for each assigned lamp.
- `fade([blue, green], 2)` is shorthand for `[fade(blue, 2), fade(green, 2)]`.
- Each `curve` describes one step with a list of colors or numbers. To alternate control colors while fading every lamp to black, use `yield [curve([blue, black], 3), curve([green, black], 3)]`.
- `sequence(...items)` plays its arguments once. `loop(...items)` cycles through them forever. `repeat(input, count)` repeats one step or sequence, defaulting to forever. Each iteration of an endless loop must advance time.

## Declare and mix starting colors

An `Animation<Color>` pairs a starting color with a `Sequence<Color>`. Use `from(start, body)` to supply the start and `enter(clip, seconds)` to fade into it from the previous endpoint. A `GroupAnimation<Color>` can supply a different starting color or sequence for each lamp.

```ts
import { black, enter, fade, from, hsb, sequence, type Animation, type Color, type Sequence } from "lightflow/v1"

const pulse: Sequence<Color> = sequence(fade(hsb(30), 1), fade(black, 2))
const flash: Animation<Color> = from(black, pulse)
const intro: Sequence<Color> = enter(flash, 0.5)
```

Use an animation directly as the top-level `run` to start at its declared color.

```ts
import { animation, black, enter, fade, from, hold, hsb, mix, sequence, type GroupAnimation, type Color } from "lightflow/v1"

const stripes = from([hsb(0), hsb(240)], hold(5))
const gradient = from(i => hsb(i * 30), fade(hsb(120), 4))
const wash: GroupAnimation<Color> = mix(stripes, gradient, [0.25, 0.5, 0.75])

animation({ id: "wash", name: "Wash", run: wash })
animation({ id: "dusk", name: "Dusk", run: mix(black, wash, from(1, fade(0.5, 2))) })
animation({ id: "intro", name: "Intro", run: sequence(fade(hsb(60), 1), enter(wash, 0.5)) })
```

`mix(a, b, weight)` needs known starts for all three inputs. Plain values and nonempty palettes are shorthand for constants. Zero selects `a`, one selects `b`, and 0.5 gives their midpoint. Each branch advances on its own schedule and holds its endpoint when it finishes. Here the gradient stops moving after four seconds and the mix finishes after five.

When the weight finishes and every lamp selects the same input, that input takes over at its current phase. The other input stops, even if it loops forever. The mix ends when the selected input ends, or immediately if it already finished. A weight that merely touches 0 or 1 keeps both inputs running.

`lerp(a, b, t)` and `mix(a, b, weight)` clamp the weight to 0–1. For an animated weight this applies throughout the curve, independently for each lamp. With `from(-1, fade(2, 3))`, the first second follows `a`, the second blends from `a` to `b`, and the third follows `b`.

To vary intensity, mix a color or animation with black. In Dusk, the gain falls from one to 0.5 in two seconds while the wash continues. Halving all three Oklab components gives one eighth of the linear light output before hardware mapping.

Each palette repeats independently. Lamp index 3 uses the second stripe, hue 90° and the first weight. A group’s `start` is either one shared value or a function of the zero-based lamp index. Lightflow can calculate any position directly. Keep start functions pure because playback can request the same index more than once.

## Write a generator

A synchronous generator function can inspect the selection and choose the next step. Pass the function itself so playback can create a fresh generator.

A `Sequence<Color>` yields one shared step at a time. Each lamp applies that step from its own previous endpoint. A `GroupSequence<Color>` can also yield a list of independent steps or sequences. Both receive the same context. Every `Sequence` works as a `GroupSequence`.

```ts
import { animation, fade, rgb, type Color, type GroupSequence } from "lightflow/v1"

const wave: GroupSequence<Color> = function* () {
  const { lamps } = yield
  const blue = rgb(16 / 255, 52 / 255, 97 / 255)
  const green = rgb(16 / 255, 93 / 255, 82 / 255)
  const colors = lamps.map(({ index }) => index % 2 ? green : blue)
  yield fade(colors, 1)
  while (true) {
    yield fade(colors.map(c => c === green ? blue : green), 4)
    yield fade(colors, 4)
  }
}

animation({ id: "wave", name: "Wave", run: wave })
```

An empty `yield` gives you the context immediately. `const next = yield fade(blue, 2)` resumes two virtual seconds later. Yielding an array waits for the longest selected branch. A bare `return` ends the generator. Its last output holds until the next animation takes over.

Use `yield*` to delegate to another generator. For example, the same tint can run once for the selection or independently for each lamp.

- Use `yield fade([red, blue], 1)` to fade alternating lamps in parallel. With `yield*`, JavaScript iterates the array and plays both fades on the whole selection in order.
- Use `yield* enter(clip, 1)()` to fade into a known start. Calling `yield* clip.run()` skips that start and inherits the current value. For a mixed clip, the remaining controls still assume the original starting value.

```ts
import { animation, enter, fade, from, hold, mix, rgb, type Sequence, type Color } from "lightflow/v1"

const red = rgb(1, 0, 0)
const blue = rgb(0, 0, 1)
const tint: Sequence<Color> = enter(mix(from(blue, hold(2)), red, 0.5), 0.25)

animation({
  id: "tint",
  name: "Tint",
  *run() {
    yield fade([red, blue], 1)
    yield* tint()
    yield [tint, hold(2)]
  },
})
```

`SequenceInput<A>` accepts a timed step or a sequence. `GroupSequenceInput<A>` also accepts per-lamp lists and group sequences. Use `yield* sequence(input)()` to delegate to either kind of input. With one argument, `sequence` wraps a step or per-lamp list in a generator factory and returns an existing factory unchanged.

The `Context` you get from `yield` contains virtual seconds in `time`, the selected lamp `count` and the list of `lamps`. Each lamp has a zero-based `index` and physical `memberCount`. An array child sees a single lamp at index zero. Playback tracks each lamp's previous endpoint automatically.

Lightflow sorts selected entities by ID and expands each composite in member order. The first occurrence of a wrapper determines its place and brightness mapping. Only lamps with native fades participate. A legacy multi-output lamp occupies one position. Identical concurrent commands can share a Zigbee group.

## Write a combinator

An `Animation` pairs a starting value with a sequence. To stagger a clip, keep its start and delay its sequence by a different amount on each lamp. A hold preserves the starting value, so this also works when `clip` came from `mix`.

```ts
import { animation, black, fade, from, hold, rgb, sequence, type Animation, type GroupAnimation, type Value } from "lightflow/v1"

function stagger<A extends Value>(clip: Animation<A>, gap: number): GroupAnimation<A> {
  return {
    start: clip.start,
    *run() {
      const { lamps } = yield
      yield lamps.map(({ index }) => sequence(hold(index * gap), clip.run))
    },
  }
}

const rise = from(black, fade(rgb(0, 0, 1), 2))
animation({ id: "cascade", name: "Cascade", run: stagger(rise, 0.5) })
```

The first lamp gets `hold(0)` and fades immediately. Each following lamp starts half a second later. [Ocean](ocean.ts) also staggers lamps. [Sparkle](aurora.ts) uses one shared background with an independent weight for each lamp.

## Log messages and stop on errors

The global `console` supports `debug`, `log`, `info`, `warn` and `error`. Each method accepts any number of arguments. Use separate arguments or template strings for values. Lightflow prints objects as JSON and leaves format strings like `%s` unchanged.

```ts
import { animation, fade, hsb } from "lightflow/v1"

animation({
  id: "pair",
  name: "Pair",
  *run() {
    const { count } = yield
    console.log("Starting pair", { count })
    if (count < 2) throw new Error("Pair needs at least two lamps")
    yield fade([hsb(30), hsb(210)], 3)
  },
})
```

In Home Assistant, set the logger `custom_components.lightflow.animations.console` to `info` to see `console.log` and `console.info`, or to `debug` to see all five methods. Playback messages include the collection, animation ID and virtual time. They can appear before the lamps change because the engine plans ahead. Top-level code also runs during discovery, when messages carry the filename.

`console.error` reports a problem and continues. An uncaught exception rejects startup or stops the running animation and releases its lamps. Each planning window forwards up to 16 messages of up to 512 characters each, with one warning if more messages were suppressed.

## Playback limits

- Each collection is one file of up to 64 KiB. Use 1–80 letters A–Z or a–z, digits, hyphens or underscores for the filename stem. Keep IDs unique within the file and use 1–128 printable characters with no leading or trailing spaces. Lightflow evaluates the top level during discovery and again at playback. Use erasable TypeScript and explicit type imports. Only `lightflow/v1` is available for import.
- Custom animations stop on reload or restart. A higher-priority request can mask the output while virtual time advances. Release the key to remove a completed animation’s last value.
- The engine seeds randomness once at playback. It plans ten seconds ahead initially and refills five seconds at a time. Each window allows 512 per-lamp curves, subject to execution limits. Use fewer, longer curves for large selections. Positive durations range from one microsecond to one day. The maximum composed degree is 16. The renderer normally budgets five subdivisions per second and leaves 50 ms between animation commands. Short authored steps and the two legs of a flash can use the shorter interval. Actual timing and colors vary by bulb.
- Animations run without clocks, timers, network, Home Assistant state or filesystem access. Collections share the engine’s WebAssembly sandbox. A script error stops that run. Exhausting the shared execution budget can stop all effects. Only install collections you trust. Animations can cause rapid changes in real lights.
