import { clamp } from "../math.ts"
import type { Color } from "./color.ts"
type Value = number | Color | readonly (number | Color)[]
export type Points<A> = readonly [A, ...A[]]
export const MAX_DEGREE = 16

function linear(a: number, b: number, t: number) {
  const delta = b - a
  // Finite endpoints of opposite signs can have an unrepresentable difference.
  return Number.isFinite(delta) ? a + delta * t : (1 - t) * a + t * b
}

/** Raw affine arithmetic. Bézier coefficients and color gains can exceed one. */
export function interpolate<A extends Value>(a: A, b: A, t: number): A {
  if (t === 0) return a
  if (t === 1) return b
  if (typeof a === "number" && typeof b === "number") return linear(a, b, t) as A
  if (Array.isArray(a) && Array.isArray(b) && a.length === b.length)
    return a.map((v: number | Color, i) => interpolate(v, b[i], t)) as unknown as A
  if (typeof a === "object" && "L" in a && typeof b === "object" && "L" in b) {
    return { L: linear(a.L, b.L, t), a: linear(a.a, b.a, t), b: linear(a.b, b.b, t) } as A
  }
  throw new TypeError("Curve values must have the same shape")
}

/** De Casteljau subdivision. Both pieces include the exact cut value. */
export function split<A extends Value>(points: Points<A>, t: number): [Points<A>, Points<A>] {
  const row = [...points]
  const left: [A, ...A[]] = [points[0]],
    right: [A, ...A[]] = [row.at(-1)!]
  while (row.length > 1) {
    for (let i = 0; i < row.length - 1; i++) row[i] = interpolate(row[i]!, row[i + 1]!, t)
    row.pop()
    left.push(row[0]!)
    right.unshift(row.at(-1)!)
  }
  return [left, right]
}

// A Bézier curve lies inside the range of its controls. Subdivide only where
// that range straddles a limit, then join adjacent spans of the same kind.
// In particular, a control above one need not mean the curve exceeds one.
export function weightSpans(controls: Points<number>) {
  const spans: { end: number; limit?: 0 | 1 }[] = []
  function append(end: number, limit?: 0 | 1) {
    const last = spans.at(-1)
    if (last && last.limit === limit) last.end = end
    else spans.push({ end, limit })
  }
  function visit(points: Points<number>, start: number, end: number) {
    const low = Math.min(...points),
      high = Math.max(...points)
    if (high <= 0) return append(end, 0)
    if (low >= 1) return append(end, 1)
    if (low >= 0 && high <= 1) return append(end)
    const mid = start + (end - start) / 2
    if (points.length > 2 && end - start > Number.EPSILON && high - low > 1e-10) {
      const [left, right] = split(points, 0.5)
      visit(left, start, mid)
      visit(right, mid, end)
      return
    }
    // Linear fades have exact crossings. Use the chord for a curved
    // crossing once the entire range falls below numerical tolerance.
    const a = points[0],
      b = points.at(-1)!
    const crossing = (v: number) => start + (end - start) * ((v - a) / (b - a))
    if (a <= 0 && b <= 0) return append(end, 0)
    if (a >= 1 && b >= 1) return append(end, 1)
    if (a < 0 || a > 1) append(crossing(clamp(a)), a < 0 ? 0 : 1)
    if (b < 0 || b > 1) {
      append(crossing(clamp(b)))
      append(end, b < 0 ? 0 : 1)
    } else append(end)
  }
  visit(controls, 0, 1)
  return spans
}

export function at<A extends Value>(p: Points<A>, t: number): A {
  if (t <= 0 || p.length === 1) return p[0]
  if (t >= 1) return p.at(-1)!
  // Accumulate normalized weights from the nearer endpoint. This needs one
  // pass and no triangle of intermediate values in the bounded QuickJS heap.
  const forward = t <= 0.5
  const factor = forward ? t / (1 - t) : (1 - t) / t
  let value = forward ? p[0] : p.at(-1)!
  let sum = 1,
    weight = 1
  for (let i = 1; i < p.length; i++) {
    weight *= (factor * (p.length - i)) / i
    sum += weight
    value = interpolate(value, p[forward ? i : p.length - 1 - i]!, weight / sum)
  }
  return value
}

export function elevate<A extends Value>(p: Points<A>, degree: number): Points<A> {
  if (p.length === 1) return Array(degree + 1).fill(p[0]) as [A, ...A[]]
  while (p.length <= degree) {
    const row: [A, ...A[]] = [p[0]]
    for (let i = 1; i < p.length; i++) row.push(interpolate(p[i]!, p[i - 1]!, i / p.length))
    row.push(p.at(-1)!)
    p = row
  }
  return p
}

function choose(n: number, k: number) {
  let x = 1
  for (let i = 1; i <= k; i++) x = (x * (n - i + 1)) / i
  return x
}

/** Multiply Bernstein basis functions on the same interval. Coefficients on
 * each diagonal sum to one, so even vector-valued curves need only lerp. */
export function blend<A extends Value>(a: Points<A>, b: Points<A>, w: Points<number>): Points<A> {
  const n = Math.max(a.length, b.length) - 1,
    m = w.length - 1
  // Allow extra degrees for trusted composition above the authored curve limit.
  if (n + m > MAX_DEGREE + 2) throw new RangeError("Mix exceeds maximum Bernstein degree")
  if (w.every((x) => x === 0)) return elevate(a, n + m)
  if (w.every((x) => x === 1)) return elevate(b, n + m)
  a = elevate(a, n)
  b = elevate(b, n)
  if (w.every((x) => x === w[0])) {
    const same = a.map((v, i) => interpolate(v, b[i]!, w[0])) as [A, ...A[]]
    return elevate(same, n + m)
  }
  const result: A[] = []
  for (let k = 0; k <= n + m; k++) {
    let sum = 0,
      point = a[0]
    for (let i = Math.max(0, k - m); i <= Math.min(k, n); i++) {
      const weight = choose(n, i) * choose(m, k - i)
      sum += weight
      const value = interpolate(a[i]!, b[i]!, w[k - i]!)
      point = sum === weight ? value : interpolate(point, value, weight / sum)
    }
    result.push(point)
  }
  return result as [A, ...A[]]
}
