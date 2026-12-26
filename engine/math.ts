export const clamp = (x: number, low = 0, high = 1) => Math.max(low, Math.min(high, x))

// Python rounds exact half steps to the even integer (notably 30% of 255).
export function round(x: number, digits = 0): number {
  if (digits) {
    // toFixed rounds the binary input directly but breaks exact ties upward.
    // A representable decimal half step reduces to an odd multiple of 2^(-digits-1).
    if (Number.isInteger(x * 2 ** (digits + 1))) {
      const scale = 10 ** digits
      return round(x * scale) / scale
    }
    return Number(x.toFixed(digits))
  }
  const lower = Math.floor(x)
  return x - lower === 0.5 && lower % 2 === 0 ? lower : Math.round(x)
}

// JS remainder keeps the sign of the dividend.
export function mod(x: number, period: number): number {
  const remainder = x % period
  return remainder < 0 ? remainder + period : remainder
}

// No infinities in state crossing the JSON boundary.
export const deadline = (at: number) => (at === Infinity ? null : at)
