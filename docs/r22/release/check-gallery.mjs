// From repository root. No connections to app servers, no desktop control.
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { createHash } from "node:crypto";
import puppeteer from "puppeteer-core";
import path from "node:path";

const directory = "docs/r22/";
const chrome =
  process.env.CHROME_PATH ||
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const files = [directory + "showcase.html", process.argv[2]].filter(Boolean);
const bytes = async (file) =>
  createHash("sha256")
    .update(await readFile(file))
    .digest("hex");
const checks = JSON.parse(await readFile(directory + "ui/report.json")).checks;
const screens = Object.fromEntries(
  await Promise.all(
    checks.map(async (key) => [
      key,
      await bytes(directory + "ui/" + key + ".png"),
    ]),
  ),
);
const data = { screens, views: [] };
const browser = await puppeteer.launch({
  executablePath: chrome,
  headless: true,
  args: ["--disable-background-networking", "--disable-component-update"],
});
try {
  for (const [index, file] of files.entries()) {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => {
      if (!/^(file|data):/.test(r.url())) errors.push(r.url().split(":")[0]);
    });
    await page.setOfflineMode(true);
    for (const [width, height, theme] of [
      [1440, 990, "light"],
      [390, 844, "dark"],
    ]) {
      await page.setViewport({ width, height });
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
      ]);
      await page.goto(pathToFileURL(path.resolve(file)).href);
      const result = await page.evaluate(async () => {
        const el = (q) => document.querySelector(q),
          select = el("select"),
          img = el("img"),
          failed = [];
        for (let j = 0; j < 2; j++) {
          if (j) el("#language").click();
          for (let i = 0; i < select.length; i++) {
            select.selectedIndex = i;
            select.dispatchEvent(new Event("change"));
            await img.decode();
            const rect = img.getBoundingClientRect();
            if (
              !img.naturalWidth ||
              !img.naturalHeight ||
              rect.width < 280 ||
              rect.height < 250 ||
              el("html").scrollWidth > innerWidth ||
              !img.alt ||
              !el("p").textContent
            )
              failed.push(i);
          }
        }
        el("#next").click();
        el("#zoom").click();
        const zoom = el("figure").classList.contains("zoom");
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
        return {
          count: select.length,
          failed,
          zoom,
          reset: !el("figure").classList.contains("zoom"),
          wrap: select.selectedIndex === 0,
        };
      });
      assert.deepEqual(result, {
        count: checks.length,
        failed: [],
        zoom: true,
        reset: true,
        wrap: true,
      });
      assert.deepEqual(errors, []);
      data.views.push({
        type: index ? "single" : "relative",
        width,
        height,
        theme,
        languages: ["zh-CN", "en"],
        ...result,
      });
    }
    await page.close();
    data[index ? "single" : "relative"] = await bytes(file);
  }
  await writeFile(
    directory + "release/offline.json",
    JSON.stringify(data, null, 2) + "\n",
  );
  console.log("Offline screen tour passed", data.views.length, checks.length);
} finally {
  await browser.close();
}
