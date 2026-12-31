import { gamma, hs as toHS, linear, whiteRGB, type HS, type XY } from "../color.ts"
import { clamp, mod, round } from "../math.ts"
import { interpolate } from "./bernstein.ts"

/** Oklab relative to D65. A color includes its intensity. */
export type Color = Readonly<{ L: number; a: number; b: number }>
export const black: Color = Object.freeze({ L: 0, a: 0, b: 0 })
type Triple = [number, number, number]

function unit(value: number, name: string) {
  if (!Number.isFinite(value)) throw new RangeError(`Expected finite ${name}`)
  return clamp(value)
}

export function oklab(L: number, a: number, b: number): Color {
  if (![L, a, b].every(Number.isFinite)) throw new RangeError("Invalid Oklab color")
  return { L, a, b }
}

// D65 transformation matrices from https://www.w3.org/TR/css-color-4/#color-conversion-code
function fromXYZ(x: number, y: number, z: number): Color {
  const l = Math.cbrt(0.819022438 * x + 0.36190626 * y - 0.128873782 * z)
  const m = Math.cbrt(0.032983654 * x + 0.929286862 * y + 0.036144666 * z)
  const s = Math.cbrt(0.048177189 * x + 0.264239532 * y + 0.633547828 * z)
  return oklab(
    0.210454268 * l + 0.793617775 * m - 0.004072043 * s,
    1.977998532 * l - 2.428592242 * m + 0.45059371 * s,
    0.025904042 * l + 0.782771712 * m - 0.808675755 * s,
  )
}

function xyz({ L, a, b }: Color): Triple {
  const l = (L + 0.396337777 * a + 0.215803757 * b) ** 3
  const m = (L - 0.105561346 * a - 0.063854173 * b) ** 3
  const s = (L - 0.089484178 * a - 1.291485548 * b) ** 3
  return [
    1.226879876 * l - 0.557814994 * m + 0.281391046 * s,
    -0.040575745 * l + 1.112286803 * m - 0.071711058 * s,
    -0.076372937 * l - 0.421493332 * m + 1.58692402 * s,
  ]
}

export function channels(x: number, y: number, z: number): Triple {
  return [
    3.240969942 * x - 1.537383178 * y - 0.49861076 * z,
    -0.969243636 * x + 1.875967502 * y + 0.041555057 * z,
    0.05563008 * x - 0.203976959 * y + 1.056971514 * z,
  ]
}

export function rgb(red: number, green: number, blue: number): Color {
  const r = linear(unit(red, "sRGB red")),
    g = linear(unit(green, "sRGB green")),
    b = linear(unit(blue, "sRGB blue"))
  return fromXYZ(
    0.412390799 * r + 0.357584339 * g + 0.180480788 * b,
    0.212639006 * r + 0.715168679 * g + 0.072192315 * b,
    0.019330819 * r + 0.11919478 * g + 0.950532152 * b,
  )
}

function withBrightness(color: Color, brightness: number): Color {
  const level = unit(brightness, "brightness")
  if (level === 1) return color
  // Linear light scales with the cube of Oklab gain. Normalize the converted
  // peak so matrix roundoff cannot change which way a half step rounds.
  return interpolate(black, color, Math.cbrt(level / peak(color)))
}

// Across the six hue sectors, each sRGB channel moves between max and max − chroma.
function hueColor(hue: number, max: number, chroma: number): Color {
  if (!Number.isFinite(hue)) throw new RangeError("Expected finite hue")
  const sector = mod(hue, 360) / 60
  const component = (i: number) => max - chroma * clamp(2 - Math.abs(mod(sector + i, 6) - 3))
  return rgb(component(0), component(4), component(2))
}

export function hsb(hue: number, saturation = 1, brightness = 1): Color {
  return withBrightness(hueColor(hue, 1, unit(saturation, "saturation")), brightness)
}

export function hsl(hue: number, saturation = 1, lightness = 0.5): Color {
  const l = unit(lightness, "lightness")
  const halfChroma = unit(saturation, "saturation") * Math.min(l, 1 - l)
  return hueColor(hue, l + halfChroma, 2 * halfChroma)
}

export function kelvin(temperature: number, brightness = 1): Color {
  if (!(temperature >= 1000 && temperature <= 10000)) throw new RangeError("Expected 1000–10000 K")
  const [r, g, b] = whiteRGB(temperature)
  return withBrightness(rgb(r / 255, g / 255, b / 255), brightness)
}

export function xy(x: number, y: number, brightness = 1): Color {
  x = unit(x, "x")
  y = unit(y, "y")
  if (y === 0 || x + y > 1) throw new RangeError("Invalid xy chromaticity")
  const z = 1 - x - y
  // Normalize intensity without clipping wide gamut chromaticity to sRGB.
  const peak = Math.max(...channels(x, y, z))
  return withBrightness(fromXYZ(x / peak, y / peak, z / peak), brightness)
}

export function peak(color: Color): number {
  return Math.max(...channels(...xyz(color)))
}

// XYZ is cubic in Oklab. Factor out a common scale before cubing to avoid
// overflow. It cancels in chromaticity, hue, saturation and peak ratios.
export function normalize(color: Color) {
  const { L, a, b } = color
  const scale = Math.max(1, Math.abs(L), Math.abs(a), Math.abs(b))
  return {
    color: scale === 1 ? color : { L: L / scale, a: a / scale, b: b / scale },
    scale,
  }
}

// Bound lightness only for lamp output. Keep the original curve intact.
export function forLamp(color: Color) {
  return normalize(color.L >= 0 && color.L <= 1 ? color : { ...color, L: clamp(color.L) })
}

export function intensity(color: Color): number {
  const { color: unitColor, scale } = forLamp(color)
  return clamp(peak(unitColor) * scale * scale * scale)
}

export function chromaticity(color: Color): XY {
  const [x, y, z] = xyz(forLamp(color).color).map((v) => Math.max(0, v)) as Triple
  const sum = x + y + z
  if (!sum || !y) return { x: 0.3127, y: 0.329 }
  const xn = round(x / sum, 6)
  return { x: xn, y: round(Math.min(1 - xn, y / sum), 6) }
}

export function hueSaturation(color: Color): HS {
  const rgb = channels(...xyz(forLamp(color).color))
  const peak = Math.max(...rgb, 1e-10)
  const [h, s] = toHS(...(rgb.map((v) => gamma(clamp(v / peak))) as Triple))
  return s < 0.001 ? [0, 0] : [round(h, 4), round(s, 4)]
}
