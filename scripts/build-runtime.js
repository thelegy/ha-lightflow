import { build } from "esbuild"
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs"

const dir = "custom_components/lightflow/dist/"
mkdirSync(dir, { recursive: true })
copyFileSync("scripts/quickjs.LICENSE", dir + "quickjs.LICENSE")
copyFileSync("node_modules/quickjs-wasi/quickjs.wasm", dir + "quickjs.wasm")
const { metafile } = await build({
  entryPoints: ["scripts/transpile.js"],
  bundle: true,
  minify: true,
  outfile: dir + "transpile.js",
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
      "## " +
      name +
      "\n\n" +
      readFileSync("node_modules/" + name + "/LICENSE", "utf8").trim(),
  )
writeFileSync(dir + "vendor.LICENSE.md", licenses.join("\n\n") + "\n")

await build({
  entryPoints: ["engine/host.ts"],
  bundle: true,
  minify: true,
  platform: "neutral",
  format: "iife",
  globalName: "lightflow",
  target: "es2022",
  outfile: dir + "engine.js",
})

await build({
  entryPoints: ["engine/animation/sdk.ts"],
  bundle: true,
  minify: true,
  platform: "neutral",
  format: "esm",
  target: "es2022",
  outfile: dir + "v1.js",
})
