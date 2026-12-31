import { EvalFlags, QuickJS } from "quickjs-wasi";
import type { Cue, Event, Plan, State } from "../engine/index.ts";
import type { StepJob } from "../engine/host.ts";
import type { Transition } from "../engine/native.ts";
import { lamps } from "./lamps.ts";

export interface Runtime {
  wasm: WebAssembly.Module;
  transpile: string;
  sdk: string;
  engine: string;
}

async function evaluateModule(vm: QuickJS, source: string) {
  const module = vm.evalCode(source, "<collection>", EvalFlags.TYPE_MODULE);
  if (module.promiseState === 0)
    throw new Error("Cannot suspend collection initialization");
  const result = await vm.resolvePromise(module);
  module.dispose();
  if ("error" in result)
    throw new Error(result.error.consume((v) => v.toString()));
  result.value.dispose();
}

function validPoints(points: unknown): points is Cue["points"] {
  return (
    Array.isArray(points) &&
    points.length >= 1 &&
    points.length <= 17 &&
    points.every(
      (p) =>
        p &&
        Object.keys(p).length === 3 &&
        [p.L, p.a, p.b].every(Number.isFinite),
    )
  );
}

type ScheduledCue = { dispatch: number; cue: Cue };

// Match animations/model.py at the guest boundary. Only bounded, validated
// numbers cross into the separate controller VM.
function decode(
  text: string,
  previous: number,
  until: number,
  queues: ScheduledCue[][],
  dispatch: number,
) {
  if (text.length > 256 * 1024) throw new Error("Oversized animation response");
  const [batch, done] = JSON.parse(text);
  if (typeof done !== "boolean" || !Array.isArray(batch) || batch.length > 512)
    throw new Error("Invalid animation batch");
  let last = previous + 1;
  let count = 0;
  for (const [at, members, points, duration] of batch) {
    if (
      !Number.isInteger(at) ||
      at < last ||
      at > until ||
      !Number.isFinite(duration) ||
      duration < 0 ||
      duration > 86400 ||
      !Array.isArray(members) ||
      !members.length ||
      count + members.length > 512 ||
      !validPoints(points) ||
      (!duration && points.length !== 1)
    )
      throw new Error("Invalid animation cue");
    count += members.length;
    // HA dispatches at most once per 50 ms across the entire group. Keep
    // original cue times so the controller can catch up within each batch.
    if (at > dispatch) dispatch = Math.max(at, dispatch + 50_000);
    const cue = { at: at / 1e6, points, duration };
    for (const index of members) {
      if (!Number.isInteger(index) || !queues[index])
        throw new Error("Invalid lamp");
      queues[index].push({ dispatch: dispatch / 1e6, cue });
    }
    last = at;
  }
  return { dispatch, done };
}

const memoryLimit = 32 << 20;

async function collection(runtime: Runtime, source: string) {
  const options = { wasm: runtime.wasm, memoryLimit };
  const compiler = await QuickJS.create(options);
  let code: string;
  try {
    compiler.evalCode(runtime.transpile).dispose();
    code = compiler
      .evalCode(`stripTypes(${JSON.stringify(source)})`)
      .consume((v) => v.toString());
  } finally {
    compiler.dispose();
  }

  const guest = await QuickJS.create({
    ...options,
    moduleLoader: {
      load(name) {
        if (name !== "lightflow/v1")
          throw new Error("Only lightflow/v1 is available");
        return runtime.sdk;
      },
    },
  });
  try {
    await evaluateModule(
      guest,
      `import "lightflow/v1";
      delete globalThis.Date; delete globalThis.performance;
      delete globalThis.Atomics; delete globalThis.SharedArrayBuffer;`,
    );
    await evaluateModule(guest, code);
    return guest;
  } catch (error) {
    guest.dispose();
    throw error;
  }
}

export async function discover(runtime: Runtime, file: File) {
  if (file.size > 65536) throw new Error("Collection exceeds 64 KiB");
  const source = new TextDecoder("utf-8", { fatal: true }).decode(
    await file.arrayBuffer(),
  );
  const guest = await collection(runtime, source);
  try {
    const text = guest
      .evalCode("__lightflow.ids()")
      .consume((v) => v.toString());
    if (text.length > 256 * 1024) throw new Error("Oversized animation list");
    const result: unknown = JSON.parse(text);
    if (!Array.isArray(result)) throw new Error("Invalid animation list");
    // Match the printable, trimmed IDs accepted by HA's collection library.
    const ids = result.filter(
      (id): id is string =>
        typeof id === "string" &&
        id.trim() === id &&
        /^(?:[^\p{C}\p{Z}]| ){1,128}$/u.test(id),
    );
    if (!ids.length) throw new Error("No Lightflow animations found");
    return { name: file.name, source, ids };
  } finally {
    guest.dispose();
  }
}

export async function playback(runtime: Runtime, source: string, id: string) {
  const guest = await collection(runtime, source);
  const seed = crypto.getRandomValues(new Uint32Array(1))[0];
  const args = [id, lamps.map(() => 1), 0, seed];
  guest.evalCode(`__lightflow.start(...${JSON.stringify(args)})`).dispose();

  const engine = await QuickJS.create({ wasm: runtime.wasm, memoryLimit });
  const process = engine.evalCode(runtime.engine + "\nlightflow.processBatch");
  function step(job: StepJob): Plan {
    return engine.withScope(() => {
      const input = engine.newString(JSON.stringify([job]));
      const result = engine.callFunction(process, engine.undefined, input);
      const [plan] = JSON.parse(result.toString());
      if (plan.error) throw new Error(plan.error);
      return plan;
    });
  }

  const states = lamps.map((): State | null => null);
  const queues = lamps.map((): ScheduledCue[] => []);
  let dispatch = 0;
  let previous = -1;
  let done = false;

  // Run a window ahead, combining simultaneous cues and controller wakes.
  // state.sent records each actual command and the device value it started at.
  return function advance() {
    const until = previous < 0 ? 10_000_000 : previous + 5_000_000;
    if (!done) {
      const text = guest
        .evalCode(`__lightflow.advance(${until})`)
        .consume((v) => v.toString());
      ({ dispatch, done } = decode(text, previous, until, queues, dispatch));
    }
    previous = until;
    const fades = lamps.map((lamp, index) => {
      const cues = queues[index];
      const output: Transition[] = [];
      let state = states[index];
      for (;;) {
        const now = state
          ? Math.min(cues[0]?.dispatch ?? Infinity, state.wake ?? Infinity)
          : 0;
        if (now > until / 1e6) break;
        const due = [];
        while (cues.length && cues[0].dispatch <= now)
          due.push(cues.shift()!.cue);
        const event: Event = !state
          ? { type: "scene", effect: id, cues: due }
          : due.length
            ? { type: "cues", key: "scene", cues: due }
            : { type: "tick" };
        const plan = step({
          type: "step",
          lamp,
          // A scene starts from off with full remembered brightness.
          input: { base: { level: 0 }, last_level: 1 },
          chromatic: true,
          state,
          now,
          event,
        });
        state = plan.state;
        if (plan.commands.length) output.push(state.sent[0]);
        if (state.wake !== null && state.wake <= now)
          throw new Error("Invalid engine deadline");
      }
      states[index] = state;
      return output;
    });
    return { fades, until: until / 1e6 };
  };
}
