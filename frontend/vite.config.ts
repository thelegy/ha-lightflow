import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  worker: {
    rolldownOptions: { output: { entryFileNames: "worker.js" } },
  },
  build: {
    rolldownOptions: {
      input: { panel: "panel.ts", standalone: "simulator.html" },
      output: { entryFileNames: "[name].js", chunkFileNames: "[name].js" },
    },
    modulePreload: false,
    license: { fileName: "panel.LICENSE.md" },
    outDir: "../custom_components/lightflow/dist",
    emptyOutDir: false,
    minify: "oxc",
  },
});
