/** Messages reach Home Assistant as playback plans each window. */
interface Console {
  debug(...args: unknown[]): void
  /** Alias for info. */
  log(...args: unknown[]): void
  info(...args: unknown[]): void
  warn(...args: unknown[]): void
  /** Reports an error and continues. Throw an Error to stop the animation. */
  error(...args: unknown[]): void
}
declare var console: Console

/** Lightflow's animation API. All times are virtual seconds. */
declare module "lightflow/v1" {
  export type Color = Readonly<{ L: number; a: number; b: number }>
  export type Value = number | Color
  /** A bare yield returns this context immediately, without advancing virtual time. */
  export interface Context {
    readonly time: number
    readonly count: number
    /** A per-lamp child sees one lamp at index zero. */
    readonly lamps: readonly { readonly index: number; readonly memberCount: number }[]
  }

  /** A timed Bézier segment. Playback prepends the inherited starting point.
   * The last control is the destination. Empty controls hold the starting value. */
  export type Step<A extends Value> = {
    /** Virtual seconds, from 0.000001 through 86400. Zero is valid only for empty controls. */
    readonly duration: number
    readonly controls: readonly A[]
  }
  /** Yield an array to run its entries in parallel, repeating or truncating to fit
   * the lamps. The parent resumes when the last assigned child finishes. */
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

  /** An animation pairs a starting value with a sequence. Calling run() alone
   * skips the start. Use enter(clip, seconds) to fade into the animation. */
  export type Animation<A extends Value> = Readonly<{ start: A; run: Sequence<A> }>
  export type GroupAnimation<A extends Value> = Readonly<{
    /** A shared value or a pure function of the zero-based lamp index. */
    start: A | ((index: number) => A)
    run: GroupSequence<A>
  }>
  export type AnimationInput<A extends Value> = A | Animation<A>
  export type GroupAnimationInput<A extends Value> = A | readonly A[] | GroupAnimation<A>

  export function animation(definition: {
    id: string
    name: string
    /** Steps and sequences start at black. Animations supply their own starting colors. */
    run: GroupSequenceInput<Color> | GroupAnimation<Color>
    /** Only bundled presets are restored across restarts. */
    resume?: (elapsed: number) => GroupAnimation<Color>
  }): void

  /** Bind a start without advancing time. Arrays repeat in lamp order. */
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
  /** Fade to the declared start, then play the body. */
  export function enter(clip: AnimationInput<number>, seconds: number): Sequence<number>
  export function enter(clip: AnimationInput<Color>, seconds: number): Sequence<Color>
  export function enter(clip: GroupAnimationInput<number>, seconds: number): GroupSequence<number>
  export function enter(clip: GroupAnimationInput<Color>, seconds: number): GroupSequence<Color>
  /** Run steps and sequences in order. A single sequence is returned unchanged. */
  export function sequence<A extends Value>(...items: SequenceInput<A>[]): Sequence<A>
  /** Each array runs its entries together. A single sequence is returned unchanged. */
  export function sequence<A extends Value>(...items: GroupSequenceInput<A>[]): GroupSequence<A>
  /** Repeat the sequence of arguments forever. */
  export function loop<A extends Value>(...items: SequenceInput<A>[]): Sequence<A>
  export function loop<A extends Value>(...items: GroupSequenceInput<A>[]): GroupSequence<A>
  export function repeat<A extends Value>(input: SequenceInput<A>, count?: number): Sequence<A>
  export function repeat<A extends Value>(
    input: GroupSequenceInput<A>,
    count?: number,
  ): GroupSequence<A>

  /** One Bézier step. Yield an array of curves to vary the controls by lamp. */
  export function curve<A extends Value>(controls: readonly A[], seconds: number): Step<A>
  /** Linear fade from the previous endpoint. */
  export function fade<A extends Value>(target: A, seconds: number): Step<A>
  /** Use yield fade(palette, seconds) for parallel fades. yield* iterates them in order. */
  export function fade<A extends Value>(target: readonly A[], seconds: number): readonly Step<A>[]
  /** Keep the previous value. A zero hold resumes immediately without scheduling a curve. */
  export function hold(seconds: number): Step<never>

  /** Mix two animations or constants. Each lamp's weight is clamped to 0–1.
   * Colors mix in Oklab. Halfway from black gives one eighth of the linear light.
   * If the final weights all select one input, that input alone continues. */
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

  /** Interpolate from a to b with t clamped to 0–1. */
  export function lerp(a: number, b: number, t: number): number
  export function lerp(a: Color, b: Color, t: number): Color

  export const black: Color
  /** Preserves all finite coordinates. Only lamp output clamps lightness L to 0–1. */
  export function oklab(L: number, a: number, b: number): Color
  /** Temperature in kelvin (1000–10000). Linear brightness defaults to 1 and is clamped to 0–1. */
  export function kelvin(temperature: number, brightness?: number): Color
  /** CIE xy and linear brightness (default 1) are clamped to 0–1. Requires y > 0 and x + y ≤ 1. */
  export function xy(x: number, y: number, brightness?: number): Color
  /** Each sRGB channel is clamped to 0–1. Divide 8-bit channel values by 255. */
  export function rgb(r: number, g: number, b: number): Color
  /** Hue wraps at 360°. Saturation and linear lamp brightness default to 1 and are clamped to 0–1. */
  export function hsb(hue: number, saturation?: number, brightness?: number): Color
  /** Hue wraps at 360°. Saturation (default 1) and sRGB lightness (default 0.5) are clamped to 0–1. */
  export function hsl(hue: number, saturation?: number, lightness?: number): Color
}
