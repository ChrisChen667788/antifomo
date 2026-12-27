// Run from the repository root. Requires the pinned project dependencies and
// a Chromium browser. CHROME_PATH overrides the default macOS executable.
// Set WORKSPACE_ICON_OUTPUT to keep versioned audit results in this checkout.
import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import ts from "typescript";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import puppeteer from "puppeteer-core";

const output = process.env.WORKSPACE_ICON_OUTPUT || "output/workspace-icons";
await mkdir(output, { recursive: true });

// Use the product component itself, including its optical size adjustments.
// The temporary JS file lives under this checkout for React resolution.
async function loadGlyphs() {
  const source = await readFile(
    "src/components/ui/workspace-glyph.tsx",
    "utf8",
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX,
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2020,
    },
  });
  const tmp = await mkdtemp(join(output, "render-"));
  try {
    const file = join(tmp, "glyph.mjs");
    await writeFile(file, outputText);
    return await import(pathToFileURL(file).href);
  } finally {
    await rm(tmp, { recursive: true, force: true });
  }
}

const { glyphNames, WorkspaceGlyph } = await loadGlyphs();
const mark = await readFile("src/app/icon.svg", "utf8");
const sizes = [20, 18, 16, 14, 12];
const utilitySizes = [13, 15, 17, 19, 22, 24, 26];
const picture = (symbol, width) =>
  renderToStaticMarkup(
    React.createElement(WorkspaceGlyph, { symbol, width, height: width }),
  );
const themes = ["浅色", "深色"];
const html = `<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Anti-FOMO 工作台图标</title><style>
*{box-sizing:border-box}
body{background:#fff;margin:0;font:13px -apple-system,BlinkMacSystemFont,sans-serif;color:#172033}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
h1{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
article{padding:clamp(12px,1.7vw,26px);display:grid;grid-template-columns:repeat(auto-fit,minmax(min(114px,100%),1fr));gap:8px;align-content:start}
@media(max-width:760px){main{grid-template-columns:1fr}}
article+article{background:#17191e;color:#f1f3fa}
h2{margin:0;display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;grid-column:1/-1;font-size:20px;font-weight:650;margin-bottom:10px}
small{margin-left:auto;font-size:13px;font-weight:450}
@media(max-width:980px){small{margin-left:0;flex-basis:100%}}
section{text-align:center;border:1px solid #8896ae35;border-radius:8px;padding:10px 0}
div{display:flex;justify-content:center;align-items:center;gap:6px;margin-bottom:6px}
div svg:first-child{color:#1856ce}
article+article div svg:first-child{color:#92b9ff}
</style>
<main><h1>Anti-FOMO 工作台图标</h1>
${themes
  .map(
    (
      theme,
      index,
    ) => `<article><h2>${index ? mark.replaceAll("blue", "blueNight") : mark}Anti-FOMO　工作台图标 <small>${theme}　/　${sizes.join(" · ")} px</small></h2>
${glyphNames.map((symbol) => `<section><div>${sizes.map((width) => picture(symbol, width)).join("")}</div>${symbol}</section>`).join("")}</article>`,
  )
  .join("")}</main></html>`;

const browser = await puppeteer.launch({
  headless: true,
  executablePath:
    process.env.CHROME_PATH ||
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  args: [
    "--disable-background-networking",
    "--disable-sync",
    "--no-first-run",
    "--disable-extensions",
  ],
});
try {
  const page = await browser.newPage();
  await page.setOfflineMode(true);
  await page.setViewport({ width: 1600, height: 754, deviceScaleFactor: 1.5 });
  const errors = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.setContent(html);
  await writeFile(join(output, "icons.html"), html);
  for (const width of [320, 390, 768, 1024, 1440, 1600]) {
    await page.setViewport({ width, height: 754, deviceScaleFactor: 1.5 });
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth),
      width,
    );
  }
  await page.screenshot({ path: join(output, "icons.png"), fullPage: true });
  // Sample all the remaining sizes used by buttons in the app as well.
  const extras = glyphNames
    .map((symbol) =>
      utilitySizes.map((width) => picture(symbol, width)).join(""),
    )
    .join("");
  await page.evaluate((markup) => {
    for (const main of document.querySelectorAll("article"))
      main.insertAdjacentHTML("beforeend", markup);
  }, extras);
  const stats = await page.evaluate(() =>
    Array.from(document.querySelectorAll("[data-glyph]"), (svg) => {
      const { x, y, width, height } = svg.getBBox();
      const radius = Number(svg.getAttribute("stroke-width")) / 2;
      const path = svg.querySelector("path");
      return {
        symbol: svg.dataset.glyph,
        color: getComputedStyle(svg).stroke,
        rendered:
          svg.getBoundingClientRect().width === svg.width.baseVal.value &&
          svg.getBoundingClientRect().height === svg.height.baseVal.value,
        decorative:
          svg.getAttribute("aria-hidden") === "true" &&
          svg.getAttribute("focusable") === "false",
        size: svg.width.baseVal.value,
        space: Math.min(x, y, 20 - x - width, 20 - y - height) - radius,
        segments: (path.getAttribute("d").match(/[Mm]/g) || []).length,
        length: path.getTotalLength(),
      };
    }),
  );
  // Changing the command spelling does not necessarily change an icon. Rasterise
  // the actual paths and compare alpha-mask overlap in each optical size class.
  // This flags near duplicates. It cannot certify comprehension of a symbol.
  const nearest = await page.evaluate((samples) => {
    const canvas = document.createElement("canvas");
    const width = (canvas.width = canvas.height = 60);
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.scale(width / 20, width / 20);
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    const shapes = [
      ...document.querySelectorAll("article:first-of-type [data-glyph]"),
    ];
    return samples.map((size) => {
      const masks = shapes
        .filter((svg) => svg.width.baseVal.value === size)
        .map((svg) => {
          ctx.clearRect(0, 0, 20, 20);
          ctx.lineWidth = Number(svg.getAttribute("stroke-width"));
          ctx.stroke(new Path2D(svg.querySelector("path").getAttribute("d")));
          return [
            svg.dataset.glyph,
            ctx
              .getImageData(0, 0, width, width)
              .data.filter((_, i) => i % 4 === 3),
          ];
        });
      let top = { size, score: 0, pair: [] };
      for (let i = 0; i < masks.length; i++) {
        const [name, mask] = masks[i];
        for (let j = 0; j < i; j++) {
          const [other, second] = masks[j];
          let union = 0,
            overlap = 0;
          for (let k = 0; k < mask.length; k++) {
            overlap += Math.min(mask[k], second[k]);
            union += Math.max(mask[k], second[k]);
          }
          const score = overlap / union;
          if (score > top.score) top = { size, score, pair: [name, other] };
        }
      }
      return top;
    });
  }, sizes);
  // The ellipsis consists of three short, round-capped strokes.
  const bad = stats.filter(
    (g) =>
      !g.rendered ||
      !g.decorative ||
      g.space < 0 ||
      (g.symbol === "more" ? g.segments !== 3 || g.length < 1 : g.length < 3),
  );
  const report = {
    count: glyphNames.length,
    checks: stats.length,
    themes,
    sizes: [...sizes, ...utilitySizes].sort((a, b) => a - b),
    colors: [...new Set(stats.map((g) => g.color))],
    smallestMargin: Math.min(...stats.map((g) => g.space)),
    nearest,
    errors,
    bad,
  };
  await writeFile(
    join(output, "glyphs.json"),
    JSON.stringify(report, null, 2) + "\n",
  );
  console.log(report);
  assert.equal(
    stats.length,
    glyphNames.length * themes.length * report.sizes.length,
  );
  assert.equal(report.colors.length, 4);
  assert.ok(
    nearest.every((x) => x.score > 0 && x.score < 0.95),
    "Check visually indistinguishable glyphs",
  );
  assert.equal(bad.length + errors.length, 0);
} finally {
  // Chromium helpers may inherit these pipes on macOS after the private
  // browser exits. This offline audit has already drained its diagnostics.
  const child = browser.process();
  await browser.close();
  child?.stdout?.destroy();
  child?.stderr?.destroy();
}
