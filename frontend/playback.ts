import { QuickJS } from "quickjs-wasi";
import type { Plan, State } from "../engine/index.ts";
import type { Job } from "../engine/host.ts";
import type { Transition } from "../engine/native.ts";
import { lamps } from "./lamps.ts";

export interface Runtime {
  wasm: WebAssembly.Module;
  engine: string;
}

async function create(runtime: Runtime) {
  const vm = await QuickJS.create({
    wasm: runtime.wasm,
    memoryLimit: 32 << 20,
  });
  const process = vm.evalCode(runtime.engine);
  function request(job: Job) {
    return vm.withScope(() => {
      const input = vm.newString(JSON.stringify([job]));
      const result = vm.callFunction(process, vm.undefined, input);
      const [reply] = JSON.parse(result.toString());
      if ("error" in reply) throw new Error(reply.error);
      return reply;
    });
  }
  return { vm, request };
}

export async function discover(runtime: Runtime, file: File) {
  if (file.size > 65536) throw new Error("Collection exceeds 64 KiB");
  const source = new TextDecoder("utf-8", { fatal: true }).decode(
    await file.arrayBuffer(),
  );
  const { vm, request } = await create(runtime);
  try {
    const { ids } = request({ type: "discover", source, label: file.name });
    if (!ids.length) throw new Error("No Lightflow animations found");
    return { name: file.name, source, ids };
  } finally {
    vm.dispose();
  }
}

export async function playback(runtime: Runtime, source: string, id: string) {
  const { request } = await create(runtime);
  const seed = crypto.getRandomValues(new Uint32Array(1))[0];
  request({
    type: "start",
    run: id,
    label: id,
    source,
    animation: id,
    counts: lamps.map(() => 1),
    seed,
    elapsed: 0,
    speed: 1,
  });
  const states = lamps.map((): State | null => null);
  let until = 5;
  return function advance() {
    until += 5;
    const fades = lamps.map((lamp, index) => {
      const output: Transition[] = [];
      let state = states[index];
      while (!state || (state.wake !== null && state.wake <= until)) {
        const now: number = state ? state.wake! : 0;
        const plan: Plan = request({
          type: "step",
          lamp,
          state,
          now,
          input: { base: { level: 0 }, last_level: 1 },
          chromatic: true,
          event: state
            ? { type: "tick" }
            : {
                type: "scene",
                effect: id,
                playback: { run: id, index, start: 0 },
              },
        });
        state = plan.state;
        if (plan.commands.length) output.push(state.sent[0]);
        if (state.wake !== null && state.wake <= now)
          throw new Error("Invalid engine deadline");
      }
      states[index] = state;
      return output;
    });
    return { fades, until };
  };
}
