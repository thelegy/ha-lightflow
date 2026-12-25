/** Lightflow animation SDK v1. The host supplies this module at playback. */
declare module "lightflow/v1" {
  export type HSColor = Readonly<{
    type: "hs"
    hue: number
    saturation: number
  }>
  export type TemperatureColor = Readonly<{ type: "kelvin"; kelvin: number }>
  export type XYColor = Readonly<{ type: "xy"; x: number; y: number }>
  export type Color = HSColor | TemperatureColor | XYColor

  /** Hue wraps in degrees. Saturation is 0–100, default 100. */
  export function hs(hue: number, saturation?: number): HSColor
  /** White temperature in kelvin, 1000–10000. */
  export function kelvin(temperature: number): TemperatureColor
  /** CIE chromaticity coordinates, x ≥ 0, y > 0, x+y ≤ 1. */
  export function xy(x: number, y: number): XYColor
  /** RGB channels 0–255. Discards intensity. Black has no hue. */
  export function rgb(red: number, green: number, blue: number): HSColor
  export function remap(
    value: number,
    inMin: number,
    inMax: number,
    outMin: number,
    outMax: number,
  ): number
  /** Wrap into [min, max). */
  export function wrap(value: number, min: number, max: number): number

  /** Brightness is 0–100 percent. Omitted channels keep running. */
  export type LightTarget =
    | { brightness: number; color?: Color }
    | { brightness?: number; color: Color }

  export type Fade<A> = { type: "fade"; target: A; seconds: number }
  export type Hold = { type: "hold"; seconds: number }
  export type Mix<A> = {
    type: "mix"
    inputs: [Animation<A>, Animation<A>, Animation<number>]
  }
  export type Bound = { type: "min" | "max"; inputs: Animation<number>[] }
  export type Channels =
    | { brightness: Animation<number>; color?: Animation<Color> }
    | { brightness?: Animation<number>; color: Animation<Color> }
  export type Light = { type: "light"; channels: Channels }
  type Steps<T> = Generator<T, void, unknown>
  /** Lists play in order. Pass a generator function so every use starts fresh. */
  export type Animation<A> =
    | A
    | Fade<A>
    | Hold
    | Mix<A>
    | (number extends A ? Bound : never)
    | (LightTarget extends A ? Light : never)
    | readonly Animation<A>[]
    | (() => Animation<A> | Steps<Animation<A>>)

  /** Durations use virtual seconds. */
  export function fade(target: number, seconds: number): Fade<number>
  export function fade(target: Color, seconds: number): Fade<Color>
  export function fade(target: LightTarget, seconds: number): Fade<LightTarget>
  export function hold(seconds: number): Hold
  /** Play count times, or forever when omitted. Each infinite cycle must take time. */
  export function repeat<
    T extends Animation<number> | Animation<Color> | Selection,
  >(item: T, count?: number): () => Steps<T>
  /** Virtual seconds at the current planning step, including any restored phase. */
  export function now(): number
  export function mix(
    a: Animation<number>,
    b: Animation<number>,
    weight: Animation<number>,
  ): Mix<number>
  export function mix(
    a: Animation<Color>,
    b: Animation<Color>,
    weight: Animation<number>,
  ): Mix<Color>
  export function mix(
    a: Animation<LightTarget>,
    b: Animation<LightTarget>,
    weight: Animation<number>,
  ): Mix<LightTarget>
  export { mix as lerp }
  export function min(
    first: Animation<number>,
    ...others: Animation<number>[]
  ): Bound
  export function max(
    first: Animation<number>,
    ...others: Animation<number>[]
  ): Bound
  export function clamp(
    value: Animation<number>,
    low: Animation<number>,
    high: Animation<number>,
  ): Bound
  export function light(channels: Channels): Light
  export type Distribution = {
    type: "distribute"
    make(index: number): Animation<LightTarget> | Steps<Animation<LightTarget>>
  }
  /** Start one independent animation per member in stable selection order. */
  export function distribute(make: Distribution["make"]): Distribution
  export type Selection =
    | Animation<LightTarget>
    | Distribution
    | readonly Selection[]
    | (() => Selection | Steps<Selection>)

  export interface AnimationContext {
    readonly members: number
    now(): number
    log(...values: unknown[]): void
  }

  export interface AnimationDefinition {
    id: string
    name: string
    description?: string
    version?: string
    run(context: AnimationContext): Selection | Steps<Selection>
  }

  export function animation(definition: AnimationDefinition): void
}
