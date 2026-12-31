import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { step } from "../../engine/controller.ts";
import { black, rgb } from "../../engine/animation/color.ts";
import { lampRGB, lamps } from "../lamps.ts";
import { discover, playback } from "../playback.ts";

const dist = new URL(
  "../../custom_components/lightflow/dist/",
  import.meta.url,
);
const runtime = {
  wasm: await WebAssembly.compile(readFileSync(new URL("quickjs.wasm", dist))),
  transpile: readFileSync(new URL("transpile.js", dist), "utf8"),
  sdk: readFileSync(new URL("v1.js", dist), "utf8"),
  engine: readFileSync(new URL("engine.js", dist), "utf8"),
};

test("WASM playback follows controller commands across windows, including simultaneous wakes", async () => {
  const advance = await playback(
    runtime,
    `
    import {animation, fade, rgb, sequence} from "lightflow/v1"
    const seconds: number = 10
    animation({ id: "pair", name: "Pair",
      run: sequence(fade([rgb(1,0,0), rgb(0,0,1)], seconds), fade(rgb(0,1,0), 3)) })
  `,
    "pair",
  );
  const first = advance();
  const second = advance();
  assert.equal(first.until, 10);
  assert.equal(second.until, 15);
  for (const [index, lamp] of lamps.entries()) {
    const middle = index % 2 ? rgb(0, 0, 1) : rgb(1, 0, 0);
    const expected = [];
    let state = null;
    let now = 0;
    let secondCue = false;
    while (now <= 15) {
      const event =
        now === 0
          ? {
              type: "scene",
              effect: "pair",
              cues: [{ at: 0, duration: 10, points: [black, middle] }],
            }
          : now === 10
            ? {
                type: "cues",
                key: "scene",
                cues: [{ at: 10, duration: 3, points: [middle, rgb(0, 1, 0)] }],
              }
            : { type: "tick" };
      const plan = step(state, lamp, now, event);
      state = plan.state;
      if (plan.commands.length) expected.push(state.sent[0]);
      if (now === 10) secondCue = true;
      now = Math.min(state.wake ?? Infinity, secondCue ? Infinity : 10);
    }
    const actual = [...first.fades[index], ...second.fades[index]];
    assert.deepEqual(actual, expected);
    assert.deepEqual(lampRGB(index, actual.at(-1), 15), [0, 255, 0]);
  }
  assert.ok(advance().fades.every((list) => !list.length));
});

test("display interpolates native xy and brightness before sRGB conversion", () => {
  const fade = {
    from: { color: { x: 0.64, y: 0.33 }, brightness: 255 },
    color: { x: 0.15, y: 0.06 },
    brightness: 0,
    at: 2,
    end: 4,
  };
  assert.deepEqual(lampRGB(0, fade, 2), [255, 0, 0]);
  assert.deepEqual(lampRGB(0, fade, 3), [188, 0, 141]);
  assert.deepEqual(lampRGB(0, fade, 4), [0, 0, 0]);
});

test("collection code has no host globals or arbitrary module imports", async () => {
  const advance = await playback(
    runtime,
    `
    import {animation, hold} from "lightflow/v1"
    if (["fetch", "document", "self", "postMessage", "Date", "process", "stripTypes", "lightflow"].some(k => k in globalThis))
      throw new Error("Host API leaked")
    animation({ id: "ok", name: "OK", run: hold(1) })
  `,
    "ok",
  );
  assert.equal(advance().until, 10);
  await assert.rejects(
    playback(runtime, 'import "unavailable"', "ok"),
    /lightflow\/v1/,
  );
  await assert.rejects(
    playback(runtime, 'throw new Error("broken")', "ok"),
    /broken/,
  );
});

test("invalid guest JSON cannot inject a controller cue", async () => {
  const advance = await playback(
    runtime,
    `
    import {animation, hold} from "lightflow/v1"
    animation({ id: "bad", name: "Bad", run: hold(1) })
    JSON.stringify = () => '[[[0,[0],[{"L":"oops","a":0,"b":0}],1]],false]'
  `,
    "bad",
  );
  assert.throws(advance, /Invalid animation cue/);
});

test("local files discover every registered animation inside a fresh WASM guest", async () => {
  const source = `
    import {animation, hold, from, hsb} from "lightflow/v1"
    if (typeof fetch !== "undefined" || typeof document !== "undefined" || globalThis.loaded)
      throw new Error("Shared global")
    globalThis.loaded = true
    const names: string[] = ["warm glow", "cool", " leading space", "x".repeat(129)]
    for (const id of names) {
      animation({id, name: id, run: from(hsb(id === "cool" ? 240 : 0), hold(5))})
    }
  `;
  const file = new File([source], "desk.ts");
  const collection = await discover(runtime, file);
  assert.deepEqual(collection, {
    name: "desk.ts",
    source,
    ids: ["warm glow", "cool"],
  });
  const advance = await playback(runtime, collection.source, collection.ids[1]);
  assert.deepEqual(lampRGB(0, advance().fades[0].at(-1), 5), [0, 0, 255]);
});

test("discovery rejects oversized, empty and broken collections", async () => {
  const load = (source) => discover(runtime, new File([source], "test.js"));
  await assert.rejects(load(" ".repeat(65537)), /64 KiB/);
  await assert.rejects(
    load("export const nothing = 1"),
    /No Lightflow animations/,
  );
  await assert.rejects(load('import "unavailable"'), /lightflow\/v1/);
  await assert.rejects(load('throw new Error("broken")'), /broken/);
});
