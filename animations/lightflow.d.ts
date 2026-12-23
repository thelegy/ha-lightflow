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
  export function clamp(value: number, min: number, max: number): number
  export function lerp(from: number, to: number, t: number): number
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

  export interface Light {
    /** Fade over virtual seconds. Defaults to an immediate change. */
    fade(target: LightTarget, duration?: number): Promise<void>
  }

  export interface LightSelection extends Light {
    /** Stable order for this run, including a single light when played alone. */
    readonly members: readonly Light[]
  }

  export interface AnimationContext {
    readonly light: LightSelection
    /** Suspend this branch for virtual seconds. */
    wait(seconds: number): Promise<void>
    /** Virtual seconds since the start of playback. */
    now(): number
    /** Debug output tagged with virtual time. */
    log(...values: unknown[]): void
  }

  export interface AnimationDefinition {
    /** Unique within this file. Keep stable when renaming an animation. */
    id: string
    name: string
    description?: string
    version?: string
    run(context: AnimationContext): Promise<void>
  }

  export function animation(definition: AnimationDefinition): void
}
