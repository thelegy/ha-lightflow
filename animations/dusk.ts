import { animation, fade, from, hsb, loop } from "lightflow/v1"

const evening = [36, 12, 340, 288, 238, 195].map((hue) => hsb(hue, 0.8, 0.85))
const night = [335, 295, 251, 219, 187, 162].map((hue) => hsb(hue, 0.9, 0.55))

animation({
  id: "dusk",
  name: "Dusk",
  run: from(evening, loop(fade(night, 8), fade(evening, 8))),
})
