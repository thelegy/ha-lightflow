"use strict"

import { transform } from "sucrase"

globalThis.stripTypes = (code) =>
  transform(code, {
    transforms: ["typescript"],
    disableESTransforms: true,
    keepUnusedImports: true,
  }).code
