import { animation, hs, type Light } from "lightflow/v1"

// On restart, join the current fade and keep its original deadline.
async function breathe(light: Light, elapsed: number) {
  const phase = elapsed % 60
  await light.fade({ brightness: 80 - 2 * Math.abs(phase - 30) })
  let rising = phase < 30
  let duration = 30 - (phase % 30)
  while (true) {
    await light.fade({ brightness: rising ? 80 : 20 }, duration)
    rising = !rising
    duration = 30
  }
}

async function rainbow(light: Light, elapsed: number) {
  const phase = elapsed % 60
  await light.fade({ color: hs(phase * 6, 90) })
  let hue = 120 * (1 + Math.floor(phase / 20))
  let duration = 20 - (phase % 20)
  while (true) {
    await light.fade({ color: hs(hue, 90) }, duration)
    hue = (hue + 120) % 360
    duration = 20
  }
}

animation({
  id: "breathe",
  name: "Breathe",
  async run({ light, now }) {
    await breathe(light, now())
  },
})

animation({
  id: "spectrum",
  name: "Spectrum",
  async run({ light, now }) {
    const elapsed = now()
    await Promise.all([breathe(light, elapsed), rainbow(light, elapsed)])
  },
})
