// Compile with the starter collections to check what authors can compose.
import {
  fade,
  hold,
  hs,
  kelvin,
  distribute,
  light,
  mix,
  repeat,
  type Animation,
  type Selection,
} from "lightflow/v1"

function* pulse() {
  yield fade(90, 1)
  yield fade(20, 1)
}

const cycle = [pulse, hold(2)] as const
const brightness: Animation<number> = repeat(cycle, 3)
light({
  brightness: mix(brightness, 100, 0.5),
  color: repeat([hs(30), hold(1)]),
})

// @ts-expect-error A shared iterator has only one cursor.
light({ brightness: pulse() })
// @ts-expect-error A list cannot contain a generator instance either.
light({ brightness: [pulse()] })
// @ts-expect-error Repetition needs a reusable animation.
repeat(pulse())
// @ts-expect-error A brightness sequence cannot contain a color.
light({ brightness: repeat([hs(10), hold(1)]) })

// Helpers can change targets within a channel and build a fresh list per cycle.
let brightnessFade = fade(80, 1)
brightnessFade = fade(20, 1)
let colorFade = fade(hs(0), 1)
colorFade = fade(kelvin(3000), 1)
let target = fade({ brightness: 80 }, 1)
target = fade({ color: hs(10) }, 1)
const sequence: Selection = [
  target,
  distribute(() => light({ brightness: brightnessFade, color: colorFade })),
]
repeat(() => sequence)
