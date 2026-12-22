import { defineConfig } from "vite";
export default defineConfig({
  build: {
    rolldownOptions: {
      input: "panel.ts",
      output: { entryFileNames: "panel.js" },
    },
    modulePreload: false,
    license: { fileName: "panel.LICENSE.md" },
    outDir: "../custom_components/lightflow",
    emptyOutDir: false,
    minify: "oxc",
  },
});
