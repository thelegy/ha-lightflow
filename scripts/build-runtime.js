import { build } from "esbuild"
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs"

const dir = "custom_components/lightflow/dist/"
mkdirSync(dir, { recursive: true })
copyFileSync("scripts/quickjs.LICENSE", dir + "quickjs.LICENSE")
copyFileSync("node_modules/quickjs-wasi/quickjs.wasm", dir + "quickjs.wasm")
const { metafile } = await build({
  entryPoints: ["engine/host.ts"],
  bundle: true,
  minify: true,
  platform: "neutral",
  mainFields: ["module", "main"],
  format: "iife",
  globalName: "lightflow",
  target: "es2022",
  banner: {
    js: "(() => { delete globalThis.Date; delete globalThis.performance; delete globalThis.Atomics; delete globalThis.SharedArrayBuffer;",
  },
  footer: { js: "return lightflow.processBatch })()" },
  outfile: dir + "engine.js",
  metafile: true,
})
const dependencies = new Set(["quickjs-wasi"])
for (const path of Object.keys(metafile.inputs)) {
  const match = path.match(/^node_modules\/((?:@[^/]+\/)?[^/]+)/)
  if (match) dependencies.add(match[1])
}
const licenses = [...dependencies]
  .sort()
  .map(
    (name) =>
      "## " + name + "\n\n" + readFileSync("node_modules/" + name + "/LICENSE", "utf8").trim(),
  )
writeFileSync(dir + "vendor.LICENSE.md", licenses.join("\n\n") + "\n")
