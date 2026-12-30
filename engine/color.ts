import { clamp, mod, round } from "./math.ts"

export type HS = readonly [hue: number, saturation: number]
export type XY = { readonly x: number; readonly y: number }
export type Color = number | HS | XY
export type Curve = readonly (readonly [
  ax: number,
  ay: number,
  bx: number,
  by: number,
  end: number,
  height: number,
])[]

export const DEFAULT_WHITE = 5000

export function sameColor(a: Color | null, b: Color | null): boolean {
  if (a === b) return true
  if (!a || !b || typeof a === "number" || typeof b === "number") return false
  if ("x" in a) return "x" in b && a.x === b.x && a.y === b.y
  return !("x" in b) && a[0] === b[0] && a[1] === b[1]
}

function cubic(a: number, b: number, c: number, d: number, t: number) {
  const u = 1 - t
  return u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d
}

// Named curves have already been validated and resolved by the host.
export function evaluate(curve: Curve | undefined, value: number): number {
  if (!curve || value <= 0 || value >= 1) return value
  let x = 0,
    y = 0
  for (const [ax, ay, bx, by, end, height] of curve) {
    if (value === end) return height
    if (value < end) {
      let lo = 0,
        hi = 1,
        t = 0
      for (let i = 0; i < 32; i++) {
        t = (lo + hi) / 2
        const pos = cubic(x, ax, bx, end, t)
        if (pos === value) break
        if (pos < value) lo = t
        else hi = t
      }
      return cubic(y, ay, by, height, t)
    }
    x = end
    y = height
  }
  return value
}

type RGB = [number, number, number]

// Match homeassistant.util.color's Helland estimate and Wide RGB D65 matrices.
// Keep full precision for relative gains. Only the xy conversions pass through
// the same 8-bit RGB steps as HA.
export function whiteRGB(kelvin: number): RGB {
  const t = clamp(kelvin, 1000, 40000) / 100
  return [
    t <= 66 ? 255 : clamp(329.698727446 * (t - 60) ** -0.1332047592, 0, 255),
    clamp(
      t <= 66
        ? 99.4708025861 * Math.log(t) - 161.1195681661
        : 288.1221695283 * (t - 60) ** -0.0755148492,
      0,
      255,
    ),
    t <= 19 ? 0 : t >= 66 ? 255 : clamp(138.5177312231 * Math.log(t - 10) - 305.0447927307, 0, 255),
  ]
}

const reference = whiteRGB(DEFAULT_WHITE)

function rgb([hue, saturation]: HS): RGB {
  const h = (hue / 360) * 6
  const s = saturation / 100
  const i = Math.floor(h),
    f = h - i
  const p = 1 - s,
    q = 1 - s * f,
    t = 1 - s * (1 - f)
  switch (i % 6) {
    case 0:
      return [1, t, p]
    case 1:
      return [q, 1, p]
    case 2:
      return [p, 1, t]
    case 3:
      return [p, q, 1]
    case 4:
      return [t, p, 1]
    default:
      return [1, p, q]
  }
}

export function hs(r: number, g: number, b: number): HS {
  const high = Math.max(r, g, b)
  const span = high - Math.min(r, g, b)
  if (!span) return [0, 0]
  const rc = (high - r) / span,
    gc = (high - g) / span,
    bc = (high - b) / span
  const h = r === high ? bc - gc : g === high ? 2 + rc - bc : 4 + gc - rc
  return [round(mod(h / 6, 1) * 360, 3), round((span / high) * 100, 3)]
}

/** Decode one normalized sRGB channel to linear light. */
export function linear(c: number) {
  return c > 0.04045 ? ((c + 0.055) / 1.055) ** 2.4 : c / 12.92
}

export function asXY(color: Color): XY {
  if (typeof color !== "number" && "x" in color) return color
  const [red, green, blue] =
    typeof color === "number" ? whiteRGB(color) : (rgb(color).map((c) => round(c * 255)) as RGB)
  const r = linear(red / 255),
    g = linear(green / 255),
    b = linear(blue / 255)
  const x = r * 0.664511 + g * 0.154324 + b * 0.162028
  const y = r * 0.283881 + g * 0.668433 + b * 0.047685
  const z = r * 0.000088 + g * 0.07231 + b * 0.986039
  const sum = x + y + z
  return { x: round(x / sum, 3), y: round(y / sum, 3) }
}

export function gamma(c: number) {
  return c <= 0.0031308 ? Math.max(0, 12.92 * c) : 1.055 * c ** (1 / 2.4) - 0.055
}

function xyToHS(point: XY): HS {
  const y = Math.max(point.y, 1e-11)
  const x = (1 / y) * point.x,
    z = (1 / y) * (1 - point.x - y)
  const r = gamma(x * 1.656492 - 0.354851 - z * 0.255038)
  const g = gamma(-x * 0.707196 + 1.655397 + z * 0.036152)
  const b = gamma(x * 0.051713 - 0.121364 + z * 1.01153)
  const peak = Math.max(1, r, g, b)
  const channel = (c: number) => Math.trunc((c / peak) * 255) / 255
  return hs(channel(r), channel(g), channel(b))
}

export function asHS(color: Color): HS {
  if (typeof color !== "number") return "x" in color ? xyToHS(color) : color
  const [r, g, b] = whiteRGB(color)
  return hs(r / 255, g / 255, b / 255)
}

export function adjustColor(color: Color, daylight: number, level: number): Color {
  let white = 2700 + 2300 * daylight
  if (typeof color === "number") {
    if (color <= 2000) return color
    const shifted = 1 / (1 / color + (1 / white - 1 / DEFAULT_WHITE))
    return round(2000 + Math.max(0, shifted - 2000) * level)
  }
  const base = "x" in color ? xyToHS(color) : color
  const warmth = (1 - level) * (1 - base[1] / 100) ** 2
  white -= (white - 2000) * warmth
  if (white === DEFAULT_WHITE) return color
  const [r, g, b] = rgb(base)
  const gains = whiteRGB(white)
  return hs(
    (r * gains[0]) / reference[0],
    (g * gains[1]) / reference[1],
    (b * gains[2]) / reference[2],
  )
}
