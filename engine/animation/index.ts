import { clamp } from "../math.ts"
import {
  blend,
  elevate,
  interpolate,
  MAX_DEGREE,
  split,
  weightSpans,
  type Points,
} from "./bernstein.ts"
import { black, type Color } from "./color.ts"

export { rgb, kelvin, hsb, hsl, xy, oklab, black, type Color } from "./color.ts"

export type Value = number | Color

export function lerp(a: number, b: number, t: number): number
export function lerp(a: Color, b: Color, t: number): Color
export function lerp(a: Value, b: Value, t: number): Value {
  return interpolate(a, b, clamp(checked(t, 0)))
}

export interface Context {
  readonly time: number
  readonly count: number
  readonly lamps: readonly { readonly index: number; readonly memberCount: number }[]
}

/** A timed Bézier segment. Playback prepends the inherited starting point.
 * The last control is the destination. Empty controls hold the starting value. */
export type Step<A extends Value> = {
  readonly duration: number
  readonly controls: readonly A[]
}
export type GroupStep<A extends Value> = Step<A> | readonly SequenceInput<A>[]

/** A sequence inherits its starting value and yields one shared step at a time. */
export type Sequence<A extends Value> = () => Generator<Step<A> | undefined, void, Context>
/** A group sequence can also assign steps or sequences to individual lamps. */
export type GroupSequence<A extends Value> = () => Generator<
  GroupStep<A> | undefined,
  void,
  Context
>

export type SequenceInput<A extends Value> = Step<A> | Sequence<A>
export type GroupSequenceInput<A extends Value> = GroupStep<A> | GroupSequence<A>

/** An animation pairs a starting value with a sequence. */
export type Animation<A extends Value> = Readonly<{ start: A; run: Sequence<A> }>
export type GroupAnimation<A extends Value> = Readonly<{
  /** A shared value or a pure function of the zero-based lamp index. */
  start: A | ((index: number) => A)
  run: GroupSequence<A>
}>
export type AnimationInput<A extends Value> = A | Animation<A>
export type GroupAnimationInput<A extends Value> = A | readonly A[] | GroupAnimation<A>

export type Definition = {
  id: string
  name: string
  run: GroupSequenceInput<Color> | GroupAnimation<Color>
  resume?: (elapsed: number) => GroupAnimation<Color>
}

function isList(value: unknown): value is readonly unknown[] {
  return Array.isArray(value)
}

function validate(duration: number, size: number) {
  if (duration === 0 && size === 0) return
  if (size > MAX_DEGREE) throw new RangeError("Invalid curve degree")
  if (!Number.isFinite(duration) || duration < 0.000001 || duration > 86400)
    throw new RangeError("Invalid duration")
}

function step<A extends Value>(controls: readonly A[], duration: number): Step<A> {
  return { duration, controls }
}

export function curve<A extends Value>(controls: readonly A[], seconds: number): Step<A> {
  validate(seconds, controls.length)
  if (controls.some(isList))
    throw new TypeError(
      "Curve controls cannot be palettes. Use an array of curves for multiple lamps",
    )
  return step(controls, seconds)
}

export function fade<A extends Value>(target: A, seconds: number): Step<A>
export function fade<A extends Value>(target: readonly A[], seconds: number): readonly Step<A>[]
export function fade<A extends Value>(
  target: A | readonly A[],
  seconds: number,
): Step<A> | readonly Step<A>[] {
  validate(seconds, 1)
  if (isList(target) && !target.length) throw new RangeError("Empty palette")
  const to = (value: A) => step([value], seconds)
  return isList(target) ? target.map(to) : to(target)
}

export function hold(seconds: number): Step<never> {
  return curve<never>([], seconds)
}

type Start<A extends Value> = GroupAnimation<A>["start"]

function asStart<A extends Value>(start: Start<A> | readonly A[]): Start<A> {
  if (typeof start === "function") return start
  if (!isList(start)) return checked(start, start)
  if (!start.length) throw new RangeError("Empty starting palette")
  const palette = Array.from(start, (value) => checked(value, start[0]!))
  return (index) => palette[index % palette.length]!
}

function valueAt<A extends Value>(start: Start<A>, index: number): A {
  return typeof start === "function" ? start(index) : start
}

export function from(start: number, body: SequenceInput<number>): Animation<number>
export function from(start: Color, body: SequenceInput<Color>): Animation<Color>
export function from(
  start: number | readonly number[] | ((index: number) => number),
  body: GroupSequenceInput<number>,
): GroupAnimation<number>
export function from(
  start: Color | readonly Color[] | ((index: number) => Color),
  body: GroupSequenceInput<Color>,
): GroupAnimation<Color>
export function from<A extends Value>(
  start: Start<A> | readonly A[],
  body: GroupSequenceInput<A>,
): GroupAnimation<A> {
  return Object.freeze({ start: asStart(start), run: sequence(body) })
}

function* constant() {
  /* finishing immediately holds the starting value */
}

function isAnimation<A extends Value>(
  input: GroupSequenceInput<A> | GroupAnimationInput<A>,
): input is GroupAnimation<A> {
  return (
    typeof input === "object" &&
    !!input &&
    "start" in input &&
    "run" in input &&
    typeof input.run === "function"
  )
}

function asAnimation<A extends Value>(input: GroupAnimationInput<A>): GroupAnimation<A> {
  if (isAnimation(input)) return input
  if (typeof input === "function" || (!isList(input) && isStep(input)))
    throw new TypeError("Expected an animation or constant. Use from() to supply a start")
  return Object.freeze({ start: asStart(input), run: constant })
}

export function enter(clip: AnimationInput<number>, seconds: number): Sequence<number>
export function enter(clip: AnimationInput<Color>, seconds: number): Sequence<Color>
export function enter(clip: GroupAnimationInput<number>, seconds: number): GroupSequence<number>
export function enter(clip: GroupAnimationInput<Color>, seconds: number): GroupSequence<Color>
export function enter(clip: GroupAnimationInput<Value>, seconds: number): GroupSequence<Value> {
  const { start, run } = asAnimation(clip)
  validate(seconds, 1)
  return function* () {
    if (typeof start === "function") {
      const { lamps } = yield
      yield fade(
        lamps.map(({ index }) => start(index)),
        seconds,
      )
    } else {
      yield fade(start, seconds)
    }
    yield* run()
  }
}

export function sequence<A extends Value>(...items: SequenceInput<A>[]): Sequence<A>
export function sequence<A extends Value>(...items: GroupSequenceInput<A>[]): GroupSequence<A>
export function sequence<A extends Value>(...items: GroupSequenceInput<A>[]): GroupSequence<A> {
  if (items.length === 1 && typeof items[0] === "function") return items[0]
  for (const item of items) {
    if (typeof item !== "function" && !isList(item) && !isStep(item))
      throw new TypeError("Expected a step, sequence or list of per-lamp inputs")
  }
  return function* () {
    for (const item of items) {
      if (typeof item === "function") yield* item()
      else yield item
    }
  }
}

export function repeat<A extends Value>(input: SequenceInput<A>, count?: number): Sequence<A>
export function repeat<A extends Value>(
  input: GroupSequenceInput<A>,
  count?: number,
): GroupSequence<A>
export function repeat<A extends Value>(
  input: GroupSequenceInput<A>,
  count = Infinity,
): GroupSequence<A> {
  if (count !== Infinity && (!Number.isSafeInteger(count) || count < 0))
    throw new RangeError("Invalid repeat count")
  const run = sequence(input)
  return function* () {
    for (let i = 0; i < count; i++) {
      // Even an empty child must give the scheduler a chance to check progress.
      if (i) yield
      yield* run()
    }
  }
}

export function loop<A extends Value>(...items: SequenceInput<A>[]): Sequence<A>
export function loop<A extends Value>(...items: GroupSequenceInput<A>[]): GroupSequence<A>
export function loop<A extends Value>(...items: GroupSequenceInput<A>[]): GroupSequence<A> {
  return repeat(sequence(...items))
}

export function equal(a: Value, b: Value) {
  return (
    a === b ||
    (typeof a !== "number" && typeof b !== "number" && a.L === b.L && a.a === b.a && a.b === b.b)
  )
}

// Internal times are integer microseconds. A frame ends when the first lamp
// needs another curve. Other lamps keep their original, unsplit transitions.
interface TimedCurve<A> {
  start: number
  end: number
  points: Points<A>
}
interface Frame<A> {
  until: number
  /** A finished child holds at least until every active sibling reaches its next deadline. */
  earliestJoin?: number
  curves: TimedCurve<A>[]
}
const MAX_IDLE = 1024
interface Clock {
  us: number
  budget: number
  time: number
  lamps: Context["lamps"]
  perLamp?: boolean
}
type Stream<A> = Generator<Frame<A>, readonly A[]>

function checked<A extends Value>(value: A, initial: A): A {
  if (typeof initial === "number") {
    if (!Number.isFinite(value)) throw new TypeError("Expected a finite weight")
  } else {
    if (typeof value !== "object" || !value || ![value.L, value.a, value.b].every(Number.isFinite))
      throw new TypeError("Expected a Color")
    return Object.freeze({ L: value.L, a: value.a, b: value.b }) as A
  }
  return value
}

function isStep<A extends Value>(source: GroupSequenceInput<A> | A | undefined): source is Step<A> {
  return typeof source === "object" && !!source && "controls" in source && isList(source.controls)
}

function sameDuration<A extends Value>(
  items: (SequenceInput<A> | undefined)[],
): items is Step<A>[] {
  const first = items[0]
  return isStep(first) && items.every((item) => isStep(item) && item.duration === first.duration)
}

function startCurve<A extends Value>(s: Step<A>, initial: A, start: number): TimedCurve<A> {
  validate(s.duration, s.controls.length)
  const points: Points<A> = [initial, ...s.controls.map((p) => checked(p, initial))]
  return { start, end: start + Math.round(s.duration * 1e6), points }
}

function* resolve<A extends Value>(
  source: GroupSequenceInput<A>,
  initial: readonly A[],
  clock: Clock,
): Stream<A> {
  if (typeof source !== "function") return yield* resolveStep(source, initial, clock)
  const gen = source()
  if (!gen || typeof gen.next !== "function" || Symbol.asyncIterator in gen)
    throw new TypeError("Expected a synchronous generator")
  let item = gen.next()
  while (!item.done) {
    if (--clock.budget < 0) throw new RangeError("Sequence did not advance")
    if (item.value !== undefined) initial = yield* resolveStep(item.value, initial, clock)
    item = gen.next({
      time: clock.time + clock.us / 1e6,
      count: clock.lamps.length,
      lamps: clock.lamps,
    })
  }
  return initial
}

function* resolveStep<A extends Value>(
  source: GroupStep<A>,
  initial: readonly A[],
  clock: Clock,
): Stream<A> {
  if (typeof source === "function") throw new TypeError("Delegate to a sequence with yield*")
  if (!isList(source) && !isStep(source)) throw new TypeError("Expected a timed step")
  if (isList(source)) {
    if (clock.perLamp) throw new TypeError("A per-lamp sequence cannot yield a list")
    if (!source.length) throw new RangeError("Empty lamp selection")
  }
  const items = initial.map((_, i) => (isList(source) ? source[i % source.length]! : source))
  // Fades and mixes commonly produce many steps with a single deadline.
  // They need no per-lamp generators or independent clocks.
  if (!sameDuration<A>(items)) {
    const children = items.map((item, i) =>
      cursor(item, [initial[i]!], {
        ...clock,
        perLamp: true,
        lamps: Object.freeze([
          Object.freeze({ index: 0, memberCount: clock.lamps[i]!.memberCount }),
        ]),
      }),
    )
    while (true) {
      const curves = children.map((read) => read(clock.us).curves[0]!)
      let until = Infinity
      let earliestJoin = clock.us
      for (const { end } of curves) {
        if (end === Infinity) continue
        until = Math.min(until, end)
        earliestJoin = Math.max(earliestJoin, end)
      }
      if (until === Infinity) return curves.map((c) => c.points[0])
      clock.budget = MAX_IDLE
      yield { until, earliestJoin, curves }
      clock.us = until
    }
  }
  const curves: TimedCurve<A>[] = []
  for (const [i, s] of items.entries()) {
    const shared = s === items[i - 1] && equal(initial[i]!, initial[i - 1]!)
    curves.push(shared ? curves[i - 1]! : startCurve(s, initial[i]!, clock.us))
  }
  const until = curves[0]!.end
  // A zero hold must neither schedule a frame nor reset the no-progress guard.
  if (until === clock.us) return initial
  clock.budget = MAX_IDLE
  yield { until, curves }
  clock.us = until
  return curves.map((c) => c.points.at(-1)!)
}

// Reading a running branch is idempotent until its deadline. Completion
// supplies a constant to any longer siblings, without advancing this branch.
function cursor<A extends Value>(
  source: GroupSequenceInput<A>,
  initial: readonly A[],
  clock: Clock,
) {
  const stream = resolve(source, initial, clock)
  let frame: Frame<A> | undefined
  return (at: number) => {
    if (!frame || at === frame.until) {
      const next = stream.next()
      frame = next.done
        ? {
            until: Infinity,
            curves: next.value.map((v) => ({ start: at, end: Infinity, points: [v] })),
          }
        : next.value
    }
    return frame
  }
}

function portion<A extends Value>(c: TimedCurve<A>, at: number, until: number) {
  if (c.points.length === 1) return c.points
  let points = c.points
  if (at > c.start) points = split(points, (at - c.start) / (c.end - c.start))[1]
  if (until < c.end) points = split(points, (until - at) / (c.end - at))[0]
  return points
}

function clipWeight(c: TimedCurve<number>): TimedCurve<number>[] {
  const spans = weightSpans(c.points).map(({ end, limit }) => ({
    end: c.start + (c.end - c.start) * end,
    limit,
  }))
  const ticks = [c.start, ...spans.map(({ end }) => Math.round(end))]
  // Keep a transition shorter than the clock resolution on the tick that
  // contains it. Losing it altogether would also lose its final value.
  for (const [i, span] of spans.entries()) {
    if (span.limit === undefined && ticks[i] === ticks[i + 1]) {
      ticks[i] = Math.floor(spans[i - 1]?.end ?? c.start)
      ticks[i + 1] = ticks[i]! + 1
    }
  }
  const pieces: TimedCurve<number>[] = []
  for (const [i, { end, limit }] of spans.entries()) {
    if (ticks[i]! >= ticks[i + 1]!) continue
    let points: Points<number>
    if (limit !== undefined) points = [limit]
    else {
      const start = spans[i - 1]?.end ?? c.start
      const p = [...portion(c, start, end)] as [number, ...number[]]
      p[0] = spans[i - 1]?.limit ?? clamp(p[0])
      p[p.length - 1] = spans[i + 1]?.limit ?? clamp(p.at(-1)!)
      points = p
    }
    const last = pieces.at(-1)
    if (last && last.end > ticks[i]!) {
      // Multiple crossings inside one tick can only preserve its endpoints.
      last.points = [last.points[0], points.at(-1)!]
      last.end = ticks[i + 1]!
    } else pieces.push({ start: ticks[i]!, end: ticks[i + 1]!, points })
  }
  return pieces
}

function clock({ time, lamps }: Pick<Context, "time" | "lamps">): Clock {
  return { us: 0, budget: MAX_IDLE, time, lamps }
}

function startValues<A extends Value>(start: Start<A>, lamps: Context["lamps"], domain?: A) {
  return lamps.map(({ index }) => {
    const value = valueAt(start, index)
    domain ??= value
    return checked(value, domain)
  })
}

export function sameCurve<A extends Value>(x: TimedCurve<A>, y: TimedCurve<A>) {
  return (
    x === y ||
    (x.start === y.start &&
      x.end === y.end &&
      x.points.length === y.points.length &&
      x.points.every((p, j) => equal(p, y.points[j]!)))
  )
}

function* combine<A extends Value>(
  a: GroupAnimation<A>,
  b: GroupAnimation<A>,
  weight: GroupAnimation<number>,
): ReturnType<GroupSequence<A>> {
  const ctx = yield
  const initial = startValues(a.start, ctx.lamps)
  let left = cursor(a.run, initial, clock(ctx))
  let right = cursor(b.run, startValues(b.start, ctx.lamps, initial[0]), clock(ctx))
  const gain = cursor(weight.run, startValues(weight.start, ctx.lamps, 0), clock(ctx))
  // Keep the initial evaluation order for authored branches. At later
  // deadlines check the weight before resuming either input.
  if (weight.run !== constant) {
    left(0)
    right(0)
  }
  const clipped = new WeakMap<TimedCurve<number>, TimedCurve<number>[]>()
  function weightAt(c: TimedCurve<number>, at: number) {
    if (c.points.every((p) => p >= 0 && p <= 1)) return c
    let pieces = clipped.get(c)
    if (!pieces) {
      pieces = clipWeight(c)
      clipped.set(c, pieces)
    }
    return pieces.find((p) => p.end > at)!
  }
  // Only the parent can move a finished lamp. A shorter sibling's deadline
  // should not split that lamp's other ongoing fades.
  const end = (f: Frame<Value>, i: number) =>
    f.curves[i]!.end === Infinity ? (f.earliestJoin ?? Infinity) : f.curves[i]!.end
  let weightFinished = false
  let previous: { index: number; at: number; result: Step<A> } | undefined
  function read(at: number, i: number): Step<A> | undefined {
    const w = gain(at)
    // When the weight settles on one input for every lamp, only that
    // input's deadlines matter. Keep reading it at its current phase.
    if (!weightFinished && w.until === Infinity) {
      weightFinished = true
      if (w.curves.every((c) => c.points[0] <= 0)) right = left
      else if (w.curves.every((c) => c.points[0] >= 1)) left = right
    }
    const x = left(at),
      y = right(at)
    // Reuse a common background without sharing generator state.
    if (
      previous &&
      previous.at === at &&
      previous.index === i - 1 &&
      sameCurve(x.curves[i - 1]!, x.curves[i]!) &&
      sameCurve(y.curves[i - 1]!, y.curves[i]!) &&
      sameCurve(w.curves[i - 1]!, w.curves[i]!)
    ) {
      previous.index = i
      return previous.result
    }
    const amount = weightAt(w.curves[i]!, at)
    const until = Math.min(end(x, i), end(y, i), end(w, i), amount.end)
    if (until === Infinity) return
    const points = blend(
      portion(x.curves[i]!, at, until),
      portion(y.curves[i]!, at, until),
      portion(amount, at, until),
    )
    if (points.length > MAX_DEGREE + 1) throw new RangeError("Mix exceeds maximum Bernstein degree")
    const result = step<A>(points.slice(1), (until - at) / 1e6)
    previous = { index: i, at, result }
    return result
  }
  // Batch synchronous steps. Once the deadlines diverge, let the array
  // scheduler wake each output only when one of its own inputs changes.
  let at = 0
  while (true) {
    const items = ctx.lamps.map(({ index }) => read(at, index))
    if (!sameDuration<A>(items)) {
      if (items.every((item) => !item)) return
      yield items.map(
        (first, i) =>
          function* () {
            let time = at
            let item = first
            while (item) {
              yield item
              time += Math.round(item.duration * 1e6)
              item = read(time, i)
            }
          },
      )
      return
    }
    // read reuses the same step for identical inputs. A scalar mix must
    // yield a single step even when its caller selected several lamps.
    const first = items[0]!
    yield items.every((item) => item === first) ? first : items
    at += Math.round(first.duration * 1e6)
  }
}

// A mix starts at the interpolation of the three known start values.
export function mix(
  a: AnimationInput<Color>,
  b: AnimationInput<Color>,
  weight: AnimationInput<number>,
): Animation<Color>
export function mix(
  a: GroupAnimationInput<Color>,
  b: GroupAnimationInput<Color>,
  weight: GroupAnimationInput<number>,
): GroupAnimation<Color>
export function mix(
  a: AnimationInput<number>,
  b: AnimationInput<number>,
  weight: AnimationInput<number>,
): Animation<number>
export function mix(
  a: GroupAnimationInput<number>,
  b: GroupAnimationInput<number>,
  weight: GroupAnimationInput<number>,
): GroupAnimation<number>
export function mix(
  a: GroupAnimationInput<Value>,
  b: GroupAnimationInput<Value>,
  weight: GroupAnimationInput<number>,
): GroupAnimation<Value> {
  const x = asAnimation(a),
    y = asAnimation(b),
    w = asAnimation(weight)
  if (typeof weight === "number" && (weight <= 0 || weight >= 1)) return weight <= 0 ? x : y
  // Compose positions directly. Each input can have a different repeating
  // pattern, or no period at all.
  const at = (index: number) => {
    const left = valueAt(x.start, index)
    const right = valueAt(y.start, index)
    const t = valueAt(w.start, index)
    if (typeof left === "number" && typeof right === "number")
      return lerp(checked(left, 0), checked(right, 0), t)
    if (typeof left !== "number" && typeof right !== "number")
      return Object.freeze(lerp(checked(left, black), checked(right, black), t))
    throw new TypeError("Mix inputs must both be numbers or both be colors")
  }
  const indexed =
    typeof x.start === "function" || typeof y.start === "function" || typeof w.start === "function"
  return Object.freeze({
    start: indexed ? at : at(0),
    run: () => combine(x, y, w),
  })
}

export function* schedule(input: Definition["run"], memberCounts: readonly number[], elapsed = 0) {
  if (!memberCounts.length) throw new RangeError("Select at least one lamp")
  const lamps = Object.freeze(
    memberCounts.map((memberCount, index) => Object.freeze({ index, memberCount })),
  )
  const root = isAnimation(input) ? input : from(black, input)
  const read = cursor(
    root.run,
    startValues(root.start, lamps, black),
    clock({ time: elapsed, lamps }),
  )
  let at = 0
  for (;;) {
    const { curves, until } = read(at)
    yield { at, until, curves }
    if (until === Infinity) return
    at = until
  }
}

export interface Cue {
  readonly at: number
  readonly duration: number
  readonly points: Points<readonly Color[]>
}

/** Synchronized controls for inspection. Lamp dispatch consumes the original curves. */
export function* play(
  input: Definition["run"],
  memberCounts: readonly number[],
  elapsed = 0,
): Generator<Cue> {
  let previous: readonly Color[] | undefined
  for (const { at, until, curves } of schedule(input, memberCounts, elapsed)) {
    if (until === Infinity && previous?.every((v, i) => equal(v, curves[i]!.points[0]))) return
    const degree = Math.max(...curves.map((c) => c.points.length)) - 1
    const columns = curves.map((c) => elevate(portion(c, at, until), degree))
    const points = columns[0]!.map((_, i) => columns.map((p) => p[i]!)) as [Color[], ...Color[][]]
    previous = points.at(-1)
    yield { at: at / 1e6, duration: until === Infinity ? 0 : (until - at) / 1e6, points }
  }
}
