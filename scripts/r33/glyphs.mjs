// Render the real JSX icon catalogue in isolation, at every supported optical size.
// The runner requires Node 22, the app dependencies and Playwright (R26_PLAYWRIGHT).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup as render } from "react-dom/server";
import ts from "typescript";

const require = createRequire(import.meta.url);
const pw = require(process.env.R26_PLAYWRIGHT || "playwright");
const source = new URL(
  "../../src/components/ui/workspace-glyph.tsx",
  import.meta.url,
);
const out = path.resolve("glyphs");
fs.mkdirSync(out, { recursive: true });
function loadLibrary() {
  const compiled = ts.transpileModule(fs.readFileSync(source, "utf-8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  const dir = fs.mkdtempSync(path.join(out, "tmp-"));
  const entry = path.join(dir, "glyphs.cjs");
  try {
    fs.writeFileSync(entry, compiled);
    return require(entry);
  } finally {
    fs.rmSync(entry, { force: true });
    fs.rmdirSync(dir);
  }
}
const { WorkspaceGlyph, glyphNames } = loadLibrary();
assert.ok(glyphNames.length > 0, "No icons in the workspace catalogue");
const sizes = [12, 14, 16, 18, 20, 24];
const html =
  "<meta charset=utf-8><style>body{margin:0;background:#f3f6fb;color:#23395a;padding:20px;font:12px -apple-system,BlinkMacSystemFont,sans-serif}h1{font-size:17px}main{display:grid;grid-template-columns:repeat(4, 1fr);gap:8px}section{display:grid;grid-template-columns:92px repeat(6,1fr);align-items:center;justify-items:center;padding:8px;background:white;border-radius:8px}section:nth-child(even){color:#e2e9f6;background:#1d2633}b{font-weight:500;justify-self:start;padding-left:3px}</style><h1>Anti-FOMO · " +
  glyphNames.length +
  " icons at 12 / 14 / 16 / 18 / 20 / 24 px</h1><main>" +
  glyphNames
    .map(
      (symbol) =>
        "<section><b>" +
        symbol +
        "</b>" +
        sizes
          .map((width) =>
            render(React.createElement(WorkspaceGlyph, { symbol, width })),
          )
          .join("") +
        "</section>",
    )
    .join("") +
  "</main>";
fs.writeFileSync(out + "/glyphs.html", html);

for (const engine of ["chromium", "webkit"]) {
  const b = await pw[engine].launch({ headless: true });
  try {
    const p = await b.newPage({
      viewport: { width: 1392, height: 900 },
      deviceScaleFactor: 2,
    });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.name));
    p.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text().slice(0, 120));
    });
    await p.setContent(html);
    const data = await p.evaluate(() =>
      [...document.querySelectorAll("svg")].map((svg) => {
        const path = svg.querySelector("path"),
          r = path.getBBox(),
          stroke = parseFloat(getComputedStyle(path).strokeWidth),
          size = svg.getBoundingClientRect().width;
        const clearance =
          Math.min(r.x, 20 - r.x - r.width, r.y, 20 - r.y - r.height) -
          stroke / 2;
        return {
          symbol: svg.dataset.glyph,
          size,
          stroke: +stroke.toFixed(2),
          clearance: +clearance.toFixed(3),
          length: +path.getTotalLength().toFixed(1),
          round:
            getComputedStyle(path).strokeLinecap === "round" &&
            getComputedStyle(path).strokeLinejoin === "round",
        };
      }),
    );
    const bad = data.filter(
      (d, i) =>
        !(d.clearance >= 0 && d.length > 0 && d.stroke > 0 && d.round) ||
        d.size !== sizes[i % sizes.length],
    );
    console.log(
      engine,
      data.length,
      "troubled",
      bad.length,
      bad.slice(0, 8),
      errors,
    );
    fs.writeFileSync(
      out + "/glyphs-" + engine + ".json",
      JSON.stringify(
        { iconCount: glyphNames.length, sizes, errors, bad, data },
        null,
        1,
      ),
    );
    if (engine === "chromium")
      await p.screenshot({
        path: out + "/glyphs.png",
        fullPage: true,
        scale: "css",
      });
    assert.equal(data.length, glyphNames.length * sizes.length);
    assert.deepEqual(errors, []);
    assert.deepEqual(bad, []);
  } finally {
    await b.close();
  }
}
