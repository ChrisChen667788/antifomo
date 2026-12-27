// Run against the disposable R16 pipeline fixture only.
import assert from "node:assert/strict";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import path from "node:path";
import puppeteer from "puppeteer-core";
import { signInFromForm } from "./r5_browser_signin.mjs";
const dir = process.env.R16_PIPELINE_STAGE;
assert(dir && path.basename(dir).startsWith("af-pipeline-"));
const json = async (f) => JSON.parse(await readFile(path.join(dir, f), "utf8"));
const { api, web } = await json("urls.json");
for (const origin of [api, web]) assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
const fixture = await json("fixture/synthetic-access.json");
const ids = await json("fixture/pipeline.json");
const target = process.argv[2] || "output/r16/trace-ui";
await mkdir(target, { recursive: true });
const report = { mode: "isolated_headless", checks: [], errors: [] };
const browser = await puppeteer.launch({
  headless: true,
  args: ["--disable-background-networking", "--disable-extensions", "--disable-sync"],
  executablePath: process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
});
try {
  for (const tool of ["service", "review"]) {
    const p = await browser.newPage();
    p.setDefaultTimeout(27000);
    await p.setRequestInterception(true);
    p.on("request", (r) => {
      const u = new URL(r.url());
      void ([api, web].includes(u.origin) || ["data:", "blob:", "about:"].includes(u.protocol)
        ? r.continue()
        : r.abort());
    });
    p.on("pageerror", (e) => report.errors.push(e.name));
    const route =
      tool === "service"
        ? { opportunityId: ids.service, section: "delivery", caseId: ids.case }
        : { opportunityId: ids.project, section: "presales" };
    await p.setViewport({ width: 1440, height: 1024 });
    await p.goto(
      web +
        "/commercial?" +
        new URLSearchParams({ tab: "business", space: fixture.space_id, ...route, tool }),
      { waitUntil: "domcontentloaded", timeout: 90000 },
    );
    await signInFromForm(p, fixture.accounts.owner.username, fixture.accounts.owner.password);
    const summary = tool === "service" ? "核对签发条款、复验与续约缺口" : "提出议题";
    const check = tool === "service" ? "未匹配正式合同" : "从核实单发起客户验证会审";
    try {
      await p.waitForFunction(
        (label) => [...document.querySelectorAll("summary")].some((el) => el.textContent.trim() === label),
        {},
        summary,
      );
      await p.evaluate(
        (label) =>
          [...document.querySelectorAll("summary")].find((el) => el.textContent.trim() === label).click(),
        summary,
      );
      await p.waitForFunction((label) => document.body.innerText.includes(label), {}, check);
      for (const width of [1440, 390]) {
        await p.setViewport({ width, height: 950 });
        await p.evaluate(
          (label) =>
            [...document.querySelectorAll("summary")]
              .find((el) => el.textContent.trim() === label)
              ?.scrollIntoView({ block: "start" }),
          summary,
        );
        await new Promise((r) => setTimeout(r, 400));
        const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        await p.screenshot({ path: path.join(target, tool + "-" + width + ".png") });
        report.checks.push({ tool, width, check, overflow });
        assert(overflow <= 1);
      }
    } catch (err) {
      console.log(tool, await p.evaluate(() => document.body.innerText.slice(-360)));
      throw err;
    }
    await p.close();
  }
  assert.deepEqual(report.errors, []);
  await writeFile(path.join(target, "checks.json"), JSON.stringify(report, null, 2));
} finally {
  await browser.close();
}
