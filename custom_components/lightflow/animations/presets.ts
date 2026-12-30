import {
  animation,
  black,
  fade,
  hsb,
  kelvin,
  lerp,
  mix,
  type Animation,
  type Color,
  type Value,
} from "lightflow/v1"

function cycle<A extends Value>(
  points: readonly A[],
  secondsPerFade: number,
  elapsed: number,
  interpolate: (from: A, to: A, t: number) => A,
): Animation<A> {
  // On restore only the first fade can be partial. Keep its original deadline.
  const us = Math.round(elapsed * 1e6)
  const step = secondsPerFade * 1e6
  const index = Math.floor(us / step)
  const point = (i: number) => points[i % points.length]
  const offset = us % step
  const start = interpolate(point(index), point(index + 1), offset / step)
  return {
    start,
    *run() {
      yield fade(point(index + 1), (step - offset) / 1e6)
      for (let i = index + 2; ; i++) yield fade(point(i), secondsPerFade)
    },
  }
}

// Oklab gain cubes into linear light.
const levels = [Math.cbrt(0.2), Math.cbrt(0.8)]
const hues = [0, 60, 120, 180, 240, 300].map((hue) => hsb(hue, 0.9))
const breathe = (time: number) => mix(black, kelvin(5000), cycle<number>(levels, 30, time, lerp))
const spectrum = (time: number) =>
  mix(black, cycle<Color>(hues, 10, time, lerp), cycle<number>(levels, 30, time, lerp))

animation({ id: "breathe", name: "Breathe", run: breathe(0), resume: breathe })
animation({ id: "spectrum", name: "Spectrum", run: spectrum(0), resume: spectrum })
