import { animation, fade, hs, light, now } from "lightflow/v1"

// On restart, join the current fade and keep its original deadline.
function* breathe() {
  const phase = now() % 60
  yield 80 - 2 * Math.abs(phase - 30)
  let rising = phase < 30
  let duration = 30 - (phase % 30)
  while (true) {
    yield fade(rising ? 80 : 20, duration)
    rising = !rising
    duration = 30
  }
}

function* rainbow() {
  const phase = now() % 60
  yield hs(phase * 6, 90)
  let hue = 120 * (1 + Math.floor(phase / 20))
  let duration = 20 - (phase % 20)
  while (true) {
    yield fade(hs(hue, 90), duration)
    hue = (hue + 120) % 360
    duration = 20
  }
}

animation({
  id: "breathe",
  name: "Breathe",
  run: () => light({ brightness: breathe }),
})

animation({
  id: "spectrum",
  name: "Spectrum",
  run: () => light({ brightness: breathe, color: rainbow }),
})
