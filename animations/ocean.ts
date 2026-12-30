import { animation, from, fade, hold, hsb, kelvin, loop } from "lightflow/v1"

const low = hsb(210, 0.8, 0.2)
const high = hsb(210, 0.8, 0.8)
animation({
  id: "tide",
  name: "Rising tide",
  run: from(low, loop(fade(high, 3), fade(low, 5), hold(2))),
})

animation({
  id: "wave",
  name: "Wave",
  *run() {
    yield fade(kelvin(2700, 0.2), 2)
    while (true) {
      const { lamps, time } = yield
      // Each lamp gets its own deadlines. The next wave starts once all finish.
      yield lamps.map(
        ({ index }) =>
          function* () {
            const offset = index * 0.5
            yield hold(offset)
            const hue = 180 + time + offset
            yield fade(hsb(hue, 0.9, 0.8), 3)
            yield fade(hsb(hue, 0.9, 0.2), 5)
          },
      )
    }
  },
})
