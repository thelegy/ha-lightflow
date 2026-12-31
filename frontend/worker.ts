import { discover, playback } from "./playback.ts";

async function asset(file: string) {
  const response = await fetch(file);
  if (!response.ok) throw new Error(`Could not load ${file}`);
  return response;
}

async function loadRuntime() {
  const [wasm, transpile, sdk, engine] = await Promise.all([
    asset("quickjs.wasm")
      .then((r) => r.arrayBuffer())
      .then((bytes) => WebAssembly.compile(bytes)),
    asset("transpile.js").then((r) => r.text()),
    asset("v1.js").then((r) => r.text()),
    asset("engine.js").then((r) => r.text()),
  ]);
  return { wasm, transpile, sdk, engine };
}

function message(error: unknown) {
  return (error instanceof Error ? error.message : String(error)).slice(0, 512);
}

let advance: Awaited<ReturnType<typeof playback>>;
self.onmessage = async ({ data }) => {
  try {
    if (data) {
      const runtime = await loadRuntime();
      if (data.files) {
        const collections = [];
        const errors = [];
        for (const file of data.files) {
          try {
            collections.push(await discover(runtime, file));
          } catch (error) {
            errors.push(file.name + ": " + message(error));
          }
        }
        self.postMessage({ collections, errors });
        return;
      }
      advance = await playback(runtime, data.source, data.id);
    }
    self.postMessage(advance());
  } catch (error) {
    self.postMessage({ error: message(error) || "Animation failed" });
  }
};
