import {
  animation,
  distribute,
  fade,
  hold,
  hs,
  kelvin,
  now,
  repeat,
  type Color,
} from "lightflow/v1"

function crest(color: Color) {
  return [fade({ brightness: 80, color }, 3), fade({ brightness: 20 }, 5)]
}

animation({
  id: "tide",
  name: "Rising tide",
  run: () => repeat([crest(hs(210, 80)), hold(2)]),
})

animation({
  id: "wave",
  name: "Wave",
  run: () => [
    fade({ brightness: 20, color: kelvin(2700) }, 2),
    repeat(
      distribute(function* (index) {
        yield hold(index * 0.5)
        yield crest(hs(180 + now(), 90))
      }),
    ),
  ],
})
