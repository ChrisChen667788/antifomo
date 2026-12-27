import { launch, open } from "./session.mjs";
import { createRequire } from "node:module";
import fs from "node:fs";
const results = [];
const engines = process.argv[2]?.split(",") || ["chromium", "webkit"];
const roles = ["admin", "editor", "legal", "service", "records", "work"];
const sizes = [
  [320, 640, 1, true],
  [390, 844, 2, true],
  [768, 1024, 1, true],
  [1440, 960, 2, false],
  [1280, 720, 1, false],
];
fs.mkdirSync("devices", { recursive: true });
for (const engine of engines) {
  const b = await launch(engine);
  const todo = sizes.flatMap((size) => roles.map((role) => ({ role, size })));
  async function worker() {
    while (todo.length) {
      const {
        role,
        size: [width, height, factor, touch],
      } = todo.shift();
      const id = engine + "-" + role + "-" + width;
      const entry = {
        id,
        width,
        factor,
        engine,
        role,
        forced: engine === "chromium" && width === 1280,
      };
      let session;
      try {
        session = await open(
          b,
          ["records", "work"].includes(role) ? "admin" : role,
          {
            width,
            height,
            touch,
            dark: width === 390 || width === 768,
            ...(role === "records"
              ? { project: null, tab: "business" }
              : role === "work"
                ? { tool: "work" }
                : {}),
          },
        );
        const { p, faults } = session;
        if (entry.forced) await p.emulateMedia({ forcedColors: "active" });
        const w = p.locator("[data-workflow]").first();
        if (role === "editor") {
          const select = w.locator("select").first();
          await select.selectOption({ index: 1 });
          await w.locator('[aria-label="跳至条款"]').waitFor();
          const q = w.locator("[aria-label=搜索条款]");
          await q.fill("#74");
          await w.locator("[aria-label=标包条款] button").first().waitFor();
        }
        if (role === "legal" || role === "service") {
          const summary = w.locator("summary").first();
          await (touch ? summary.tap() : summary.click());
        }
        const tree = await p
          .locator("main")
          .first()
          .ariaSnapshot({ timeout: 3500 });
        entry.unnamed = tree
          .split("\n")
          .filter((l) =>
            /^-?\s*- (button|combobox|searchbox|textbox|checkbox)(?:$| \[)/.test(
              l,
            ),
          )
          .slice(0, 6);
        entry.hasTitle = tree.includes("heading");
        if (factor === 2)
          entry.scale = await p.evaluate(() => {
            const rows = [
              ...document.querySelectorAll("body,body *:not(svg *)"),
            ].map((el) => [
              el,
              parseFloat(getComputedStyle(el).fontSize),
              parseFloat(getComputedStyle(el).lineHeight),
            ]);
            for (let [e, font, line] of rows) {
              if (font)
                e.style.setProperty("font-size", font * 2 + "px", "important");
              if (line)
                e.style.setProperty(
                  "line-height",
                  line * 2 + "px",
                  "important",
                );
            }
            return rows.filter(
              ([el, n]) =>
                n > 0 && parseFloat(getComputedStyle(el).fontSize) > n * 1.98,
            ).length;
          });
        await p.evaluate(() => scrollTo(0, 0));
        await p.waitForTimeout(100);
        Object.assign(
          entry,
          await p.evaluate(() => {
            const issues = [],
              small = [],
              outside = [],
              scrollers = [],
              overlaps = [];
            const rect = (el) => el?.getBoundingClientRect();
            const a = rect(document.querySelector(".r21-mobile"));
            for (const el of document.querySelectorAll(".r23-time > *")) {
              const r = rect(el);
              if (
                a &&
                a.width &&
                r.width &&
                a.right > r.left + 1 &&
                a.bottom > r.top + 1 &&
                a.top < r.bottom - 1
              )
                overlaps.push("switch/" + el.tagName);
            }
            for (const el of document.querySelectorAll(
              ".r21-rail nav button",
            )) {
              if (
                el.offsetWidth &&
                [...el.children].some(
                  (child) => rect(child).bottom > rect(el).bottom + 1,
                )
              )
                overlaps.push("queue");
            }

            const nodes = [
              ...document.querySelectorAll("body *:not(svg,svg *)"),
            ];
            const label = (e) =>
              e.tagName.toLowerCase() +
              "#" +
              String(e.className).slice(0, 48) +
              " " +
              (e.ariaLabel || e.innerText || e.placeholder || "").slice(0, 24);
            for (const el of nodes) {
              const r = el.getBoundingClientRect(),
                c = getComputedStyle(el);
              if (
                !el.offsetWidth ||
                !el.offsetHeight ||
                r.width < 3 ||
                c.visibility === "hidden" ||
                el.closest("[inert]")
              )
                continue;
              const interactive = el.matches(
                "button,select,input:not([type=checkbox],[type=radio]),textarea,summary,a[href]",
              );
              if (interactive && (r.height < 24 || r.width < 24))
                small.push(
                  label(el) +
                    " " +
                    Math.round(r.width) +
                    "x" +
                    Math.round(r.height),
                );
              const cut = el.scrollWidth > el.clientWidth + 2,
                low = el.scrollHeight > el.clientHeight + 3;
              if (cut && ["auto", "scroll"].includes(c.overflowX))
                scrollers.push(label(el));
              if (
                (cut || low) &&
                !el.matches("input,textarea,select") &&
                el.innerText &&
                c.textOverflow !== "ellipsis" &&
                (!c.webkitLineClamp || c.webkitLineClamp === "none") &&
                ((cut && ["hidden", "clip"].includes(c.overflowX)) ||
                  (low && ["hidden", "clip"].includes(c.overflowY)))
              )
                issues.push(
                  label(el) +
                    ":" +
                    (el.scrollWidth - el.clientWidth) +
                    "x" +
                    (el.scrollHeight - el.clientHeight),
                );
              if (interactive && (r.right > innerWidth + 2 || r.left < -2)) {
                let a = el.parentElement;
                while (
                  a &&
                  !["auto", "scroll"].includes(getComputedStyle(a).overflowX)
                )
                  a = a.parentElement;
                if (!a) outside.push(label(el));
              }
            }
            return {
              overlaps,
              motion: getComputedStyle(document.documentElement).scrollBehavior,
              viewport: innerWidth,
              scroll: document.documentElement.scrollWidth,
              scaleMedia: matchMedia("(prefers-reduced-motion: reduce)")
                .matches,
              coarse: matchMedia("(pointer:coarse)").matches,
              issues: issues.slice(0, 10),
              small: small.slice(0, 6),
              outside: outside.slice(0, 5),
              scrollers: scrollers.slice(0, 3),
            };
          }),
        );
        entry.faults = faults;
        await p.screenshot({ path: "devices/" + id + ".png" });
        if (engine === "chromium" && width === 320) {
          await p.addScriptTag({
            path: createRequire(import.meta.url).resolve("axe-core/axe.min.js"),
          });
          entry.axe = await p.evaluate(async () => {
            const r = await axe.run(document, {
              runOnly: {
                type: "tag",
                values: [
                  "wcag2a",
                  "wcag2aa",
                  "wcag21a",
                  "wcag21aa",
                  "wcag22aa",
                ],
              },
            });
            return r.violations.map((v) => [
              v.id,
              v.nodes.length,
              v.nodes[0]?.target,
            ]);
          });
        }
        if (width === 320 || width === 390) {
          const first = p.locator("main button:visible:enabled").first();
          await first.focus();
          await p.keyboard.press("Tab");
          entry.tab = await p.evaluate(
            () =>
              document.activeElement !== document.body &&
              document.activeElement.getBoundingClientRect().width > 0,
          );
        }
      } catch (e) {
        entry.error = e.message.split("\n")[0].slice(0, 130);
      } finally {
        await session?.ctx.close();
      }
      results.push(entry);
      console.log(
        id,
        entry.viewport,
        entry.scroll,
        entry.issues?.length,
        entry.outside?.length,
        entry.small?.length,
        entry.unnamed?.length,
        entry.axe?.length ?? "",
        entry.error ?? "",
      );
      fs.writeFileSync("devices.json", JSON.stringify(results, null, 2));
    }
  }
  try {
    await Promise.all([worker(), worker()]);
  } finally {
    await b.close();
  }
}

if (
  results.length !== engines.length * roles.length * sizes.length ||
  results.some(
    (row) =>
      row.error ||
      row.scroll !== row.width ||
      row.viewport !== row.width ||
      row.motion !== "auto" ||
      row.tab === false ||
      !row.hasTitle ||
      [
        "issues",
        "outside",
        "overlaps",
        "small",
        "unnamed",
        "axe",
        "faults",
      ].some((key) => row[key]?.length),
  )
)
  process.exitCode = 1;
