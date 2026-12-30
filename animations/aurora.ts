import {
  animation,
  curve,
  from,
  fade,
  hold,
  kelvin,
  mix,
  loop,
  rgb,
  type GroupSequence,
} from "lightflow/v1"

const blue = rgb(16 / 255, 52 / 255, 97 / 255)
const green = rgb(16 / 255, 93 / 255, 82 / 255)
const sky = from(blue, loop(curve([blue, green, green], 15), fade(blue, 15)))

animation({ id: "sky", name: "Northern sky", run: sky })

const sparks: GroupSequence<number> = function* () {
  const { lamps } = yield
  while (true) {
    yield hold(1 + Math.random() * 3)
    const chosen = Math.floor(Math.random() * lamps.length)
    yield fade(
      lamps.map((lamp) => Number(lamp.index === chosen)),
      0.3,
    )
    yield fade(0, 0.9)
  }
}

animation({
  id: "sparkle",
  name: "Sparkle",
  run: mix(sky, kelvin(3600), from(0, sparks)),
})

animation({
  id: "pairs",
  name: "Alternating pairs",
  run: from([blue, green], loop(fade([green, blue], 4), fade([blue, green], 4))),
})
