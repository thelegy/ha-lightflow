import { animation, hs, kelvin, type Color, type Light } from "lightflow/v1"

async function crest(light: Light, color: Color) {
  await light.fade({ brightness: 80, color }, 3)
  await light.fade({ brightness: 20 }, 5)
}

animation({
  id: "tide",
  name: "Rising tide",
  async run({ light, wait }) {
    while (true) {
      await crest(light, hs(210, 80))
      await wait(2)
    }
  },
})

animation({
  id: "wave",
  name: "Wave",
  async run({ light, wait, now }) {
    await light.fade({ brightness: 20, color: kelvin(2700) }, 2)
    while (true) {
      await Promise.all(
        light.members.map(async (member, index) => {
          await wait(index * 0.5)
          await crest(member, hs(180 + now(), 90))
        }),
      )
    }
  },
})
