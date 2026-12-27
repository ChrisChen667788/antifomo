// Replay the R26 audit's right-edge candidates without its four-element cap.
import assert from "node:assert/strict";
import fs from "node:fs";
import { launch, open } from "../r26/session.mjs";

const scenes = JSON.parse(fs.readFileSync("launch/index.json", "utf8"))
  .filter((row) => row.over.length)
  .map((row) => row.name)
  .sort();
if (!scenes.length) console.log("No right-edge candidates in this run");
const results = [];
const engine = process.argv.includes("--webkit") ? "webkit" : "chromium";
const browser = await launch(engine);
async function probe(scene) {
  const [name, mode] = scene.split(":");
  assert.ok(["md", "ed", "n"].includes(mode), "Unmapped audit mode " + mode);
  const tab =
    name === "project" ? "business" : mode === "ed" ? "collaboration" : name;
  const project =
    {
      project: "bid",
      source: "bid",
      bidroom: "bid",
      terms: "service",
      fulfilment: "service",
    }[name] ?? (mode === "ed" ? "deal" : null);
  const { p, ctx, faults } = await open(
    browser,
    name === "fulfilment" ? "service" : "admin",
    {
      width: mode === "ed" ? 1440 : mode === "md" ? 390 : 1024,
      height: mode === "md" ? 844 : 960,
      dark: mode.includes("d"),
      en: mode.includes("e"),
      project,
      tab,
      tool: mode === "ed" ? name : "",
    },
  );
  try {
    const writes = [];
    await p.route("**/*", (route) => {
      if (["GET", "HEAD", "OPTIONS"].includes(route.request().method()))
        return route.fallback();
      writes.push(route.request().method());
      return route.abort();
    });
    const targets = await p.evaluateHandle(() =>
      Array.from(
        document.querySelectorAll(
          "body :is(input,select,button,tbody,article,label)",
        ),
      )
        .filter(
          (n) =>
            n.getBoundingClientRect().right > innerWidth + 2 &&
            n.clientWidth > 0,
        )
        .map((node) => {
          let box = node.parentElement;
          while (
            box &&
            !(
              box.scrollWidth > box.clientWidth &&
              /^(auto|scroll)$/.test(getComputedStyle(box).overflowX)
            )
          )
            box = box.parentElement;
          const table = node.tagName === "TBODY";
          return { node, box, table, focus: table ? box : node };
        }),
    );
    const rows = await targets.evaluate((list) =>
      list.map(({ node, box, focus }) => ({
        kind: node.tagName,
        range: box ? box.scrollWidth - box.clientWidth : 0,
        tabIndex: focus?.tabIndex,
        tab: false,
        visible: false,
        scroll: false,
      })),
    );
    // A second engine may fit every element without horizontal scrolling.
    // Real Tab navigation, with no clicks or mutations.
    for (let count = 0; count < 180 && rows.some((row) => !row.tab); count++) {
      await p.keyboard.press(
        engine === "webkit" && process.platform === "darwin" ? "Alt+Tab" : "Tab",
      );
      const i = await targets.evaluate((list) =>
        list.findIndex((t) => document.activeElement === t.focus),
      );
      if (i < 0 || rows[i].tab) continue;
      const row = rows[i];
      row.tab = true;
      if (row.kind === "TBODY") {
        for (let step = 0; step < 30; step++)
          await p.keyboard.press("ArrowRight", { delay: 72 });
        await p
          .waitForFunction(
            ({ list, index }) => {
              const { box } = list[index];
              return box.scrollLeft + box.clientWidth >= box.scrollWidth - 1;
            },
            { list: targets, index: i },
            { timeout: 1400 },
          )
          .catch(() => {});
      }
      const info = await targets.evaluate(async (list, index) => {
        const { focus, node, box, table } = list[index];
        if (!box) return {};
        await new Promise((resolve) =>
          requestAnimationFrame(() => requestAnimationFrame(resolve)),
        );
        const item = table ? node.querySelector("tr > :last-child") : node;
        const r = item.getBoundingClientRect(),
          b = box.getBoundingClientRect();
        const point = document.elementFromPoint(
          r.x + r.width / 2,
          r.y + r.height / 2,
        );
        return {
          scroll: box.scrollLeft > 0,
          visible:
            document.activeElement === focus &&
            r.left >= Math.max(0, b.left) - 1 &&
            r.right <= Math.min(innerWidth, b.right) + 1 &&
            r.top >= 0 &&
            r.bottom <= innerHeight &&
            !!point &&
            item.contains(point),
        };
      }, i);
      Object.assign(row, info);
    }
    const result = {
      scene,
      rows,
      writes: writes.length,
      faults: faults.length,
      fit: await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    };
    results.push(result);
    console.log(
      scene,
      rows.length,
      rows.filter((row) => !row.visible || !row.scroll || !row.tab),
    );
  } finally {
    await ctx.close();
  }
}
try {
  for (let i = 0; i < scenes.length; i += 4)
    await Promise.all(scenes.slice(i, i + 4).map(probe));
} finally {
  await browser.close();
}
fs.writeFileSync(
  engine === "webkit" ? "bounds-webkit.json" : "bounds.json",
  JSON.stringify(
    results.sort((a, b) => a.scene.localeCompare(b.scene)),
    null,
    2,
  ),
);
assert.ok(
  results.every(
    (r) =>
      !r.writes &&
      !r.faults &&
      r.fit &&
      r.rows.every(
        (row) => row.range > 0 && row.visible && row.scroll && row.tab,
      ),
  ),
);
