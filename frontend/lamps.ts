import { channels } from "../engine/animation/color.ts";
import { gamma } from "../engine/color.ts";
import type { Lamp } from "../engine/output.ts";
import { currentTarget, type Transition } from "../engine/native.ts";

// Keep the virtual lamp settings separate from its physical xy output.
export const lamps = Array.from({ length: 6 }, (_, index): Lamp => ({
  circadian: false,
  members: [
    {
      id: String(index),
      kind: "fade",
      on: false,
      xy: true,
      chromatic: true,
    },
  ],
}));

// Follow the controller's interrupted native fade, then map its xy and linear
// peak brightness to display RGB. The animation's Oklab curve is never sampled here.
export function lampRGB(
  index: number,
  fade: Transition | undefined,
  now: number,
) {
  const { brightness, color } = currentTarget(
    lamps[index].members[0],
    fade,
    now,
  );
  if (!color || typeof color === "number" || !("x" in color)) return [0, 0, 0];
  const { x, y } = color;
  const rgb = channels(x, y, 1 - x - y);
  const gain = brightness / 255 / Math.max(...rgb);
  return rgb.map((c) => Math.round(255 * gamma(c * gain)));
}
