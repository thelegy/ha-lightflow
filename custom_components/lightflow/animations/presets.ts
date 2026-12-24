import { animation, hs, type Light } from "lightflow/v1"

// Lightflow plans one complete cycle and repeats it from the saved epoch.
async function breathe(light: Light) {
  await light.fade({ brightness: 20 })
  await light.fade({ brightness: 80 }, 30)
  await light.fade({ brightness: 20 }, 30)
}

async function rainbow(light: Light) {
  await light.fade({ color: hs(0, 90) })
  for (const hue of [120, 240, 0]) {
    await light.fade({ color: hs(hue, 90) }, 20)
  }
}

animation({
  id: "breathe",
  name: "Breathe",
  async run({ light }) {
    await breathe(light)
  },
})

animation({
  id: "spectrum",
  name: "Spectrum",
  async run({ light }) {
    await Promise.all([breathe(light), rainbow(light)])
  },
})
