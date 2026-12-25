import {
  animation,
  distribute,
  fade,
  hold,
  light,
  mix,
  now,
  repeat,
  type Animation,
} from "lightflow/v1"

const background: Animation<number> = [20, repeat([fade(60, 30), fade(20, 30)])]
const flare = [fade(1, 0.2), fade(0, 0.8)]
const rest = flare.map(({ seconds }) => hold(seconds))

animation({
  id: "sparkle",
  name: "Sparkle",
  run({ members }) {
    // All members enter a round at the same virtual time. Draw once per round.
    let roundStart = -1
    let chosen = 0
    let delay = 0
    function* round(index: number) {
      if (roundStart !== now()) {
        roundStart = now()
        chosen = Math.floor(Math.random() * members)
        delay = 2 + Math.random() * 6
      }
      yield [hold(delay), index === chosen ? flare : rest]
    }
    return distribute((index) => {
      const weight = repeat(() => round(index))
      return light({ brightness: mix(background, 100, weight) })
    })
  },
})
