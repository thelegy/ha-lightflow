import {
  curve,
  enter,
  fade,
  from,
  hold,
  lerp,
  loop,
  mix,
  repeat,
  sequence,
  type Animation,
  type Color,
  type GroupSequence,
  type Sequence,
} from "lightflow/v1"

// Interpolation can produce intermediate values. The VM only retains Oklab coordinates.
const dark = { L: 0, a: 0, b: 0 } as const
const light = { L: 1, a: 0, b: 0, label: "white" } as const
const gray = lerp(dark, light, 0.5)
const half = lerp(0, 1, 0.5)
const weight = mix(0, 1, 0.5)
const tint = mix(dark, light, weight)
const white = from(light, hold(1))
const toWhite = enter(light, 1)
const toZero = enter(0, 1)

type Equal<A, B> = [A, B] extends [B, A] ? true : false
type Assert<T extends true> = T
export type InterpolationResults = [
  Assert<Equal<typeof half, number>>,
  Assert<Equal<typeof gray, Color>>,
  Assert<Equal<typeof weight, Animation<number>>>,
  Assert<Equal<typeof tint, Animation<Color>>>,
  Assert<Equal<typeof white, Animation<Color>>>,
  Assert<Equal<typeof toWhite, Sequence<Color>>>,
  Assert<Equal<typeof toZero, Sequence<number>>>,
]

// Inline generators must infer the context without type arguments.
const pulse = sequence(toWhite, function* () {
  const { count } = yield
  yield fade(dark, count)
})
const waves = repeat(function* () {
  const { lamps } = yield
  yield lamps.map(() => pulse)
}, 2)
const ramp = loop(function* () {
  const { time } = yield
  yield fade(1, time + 1)
})
const indexed = from((i) => (i % 2 ? light : dark), waves)
const scene = mix(tint, indexed, from(0, ramp))
export const group: GroupSequence<Color> = sequence(pulse, enter(scene, 1))

// @ts-expect-error A group cannot be nested inside a per-lamp assignment.
sequence([pulse, group])
// @ts-expect-error A per-lamp weight makes the result group-only.
export const solo: Sequence<Color> = enter(mix(dark, light, [0, 1]), 1)
// @ts-expect-error Curve controls cannot be palettes.
curve([[dark, light], dark], 3)
// @ts-expect-error A sequence must enter a clip or explicitly use its run function.
sequence(hold(1), tint)
// @ts-expect-error Mixing requires a known starting value.
mix(pulse, dark, 0.5)
// @ts-expect-error The weight also requires a known start.
mix(dark, light, fade(1, 1))
// @ts-expect-error Indexed starts must agree with the body's value type.
from((i: number) => i, pulse)
// @ts-expect-error A bare color would introduce a jump.
export const jump: Sequence<Color> = function* () {
  yield light
}
// @ts-expect-error Generators yield steps and return void.
export const invalid: Sequence<Color> = function* () {
  yield hold(1)
  return pulse
}
