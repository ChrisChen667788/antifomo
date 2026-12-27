import puppeteer from "puppeteer-core";
import { createRequire } from "node:module";
import { mkdir, writeFile } from "node:fs/promises";
import { signInFromForm } from "../r5_browser_signin.mjs";
import { setTimeout as wait } from "node:timers/promises";
const [dst = "base", choose = "", opts = ""] = process.argv.slice(2);
import { fixture, api } from "./session.mjs";
const port = Object.fromEntries(
  process.env.R26_PORTS.trim()
    .split("\n")
    .map((l) => l.split("=")),
).webport;
if (!/^\d{1,5}$/.test(port)) throw Error("Expected loopback port");
const web = "http://127.0.0.1:" + port;
const modules =
  "login today intelligence business evidence service drafts memory profile members runs migration quality outcomes portfolio pilot".split(
    " ",
  );
const tools =
  "priorities work dealroom source bidroom people terms fulfilment channels practice learning handoff intake organization".split(
    " ",
  );
const browser = await puppeteer.launch({
  headless: true,
  executablePath: process.env.R26_CHROME,
  args: [
    "--disable-background-networking",
    "--disable-sync",
    "--no-first-run",
    "--disable-extensions",
    "--lang=zh-CN",
  ],
});
await mkdir(dst, { recursive: true });
const results = [];
const base = [...modules, ...tools, "collaboration", "project"];
const scenes =
  choose === "full"
    ? [
        ...base,
        ...base.map((x) => x + ":md"),
        ...tools.map((x) => x + ":ed"),
        ...tools.map((x) => x + ":em"),
        "bidroom:k",
        "today:k",
        "bidroom:s",
        "business:s",
        "login:e",
        "intelligence:n",
        "today:n",
        "project:n",
        "business:n",
        "priorities:n",
      ]
    : choose
      ? choose.split(",")
      : base;
async function shot(scene) {
  const [name, scenario = ""] = scene.split(":"),
    isTool = tools.includes(name),
    en = scenario.includes("e"),
    dark = scenario.includes("d"),
    mobile = scenario.includes("m");
  const ctx = await browser.createBrowserContext(),
    p = await ctx.newPage();
  const row = { name: scene, errors: [] };
  results.push(row);
  try {
    const width = mobile ? 390 : scenario.includes("n") ? 1024 : 1440;
    p.setDefaultTimeout(25000);
    await p.setViewport({ width, height: mobile ? 844 : 960 });
    await p.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: dark ? "dark" : "light" },
    ]);
    await p.emulateTimezone("Asia/Shanghai");
    await p.setRequestInterception(true);
    p.on("request", (r) => {
      const u = new URL(r.url());
      if (
        ([api, web].includes(u.origin) &&
          !/wechat|weixin|collector|miniapp/i.test(u.pathname)) ||
        ["about:", "blob:", "data:"].includes(u.protocol)
      )
        r.continue();
      else r.abort();
    });
    p.on("pageerror", (e) => row.errors.push(e.message.slice(0, 130)));
    p.on("response", (r) => {
      if (r.status() >= 400)
        row.errors.push(
          r.status() + " " + new URL(r.url()).pathname.split("/").pop(),
        );
    });
    const project = {
      priorities: null,
      intake: null,
      organization: null,
      work: "deal",
      bidroom: "bid",
      terms: "service",
      fulfilment: "service",
      practice: "policy",
      handoff: "service",
      source: "bid",
      project: "bid",
    }[name];
    p.on("console", (msg) => {
      if (msg.type() === "error") row.errors.push(msg.text().slice(0, 112));
    });
    const q = {
      space: fixture.space,
      tab: isTool ? "collaboration" : name === "project" ? "business" : name,
      ...(isTool ? { tool: name } : {}),
      ...((isTool && project !== null) || name === "project"
        ? { opportunityId: fixture.projects[project ?? "deal"] }
        : {}),
    };
    await p.goto(web + "/commercial?" + new URLSearchParams(q), {
      waitUntil: "domcontentloaded",
    });
    await p.waitForSelector(".r21-language:enabled");
    if (en) await p.click(".r21-language");
    if (name !== "login") {
      const account =
        { priorities: "manager", practice: "admin", fulfilment: "service" }[
          name
        ] || "admin";
      const { username, password } = fixture[account];
      await signInFromForm(p, username, password);
      await p.waitForSelector(".r21-root main h1, .cu-topbar");
    }
    await p.waitForNetworkIdle({ idleTime: 185 });
    await p.evaluate(() => document.fonts.ready);
    if (scenario.includes("k")) {
      await p.keyboard.down("Control");
      await p.keyboard.press("k");
      await p.keyboard.up("Control");
      await wait(240);
    }
    if (scenario.includes("s")) {
      await p.click(".r23-rail-toggle");
      await wait(170);
    }
    await p.mouse.move(1, 1);
    await wait(160);
    const info = () =>
      p.evaluate(() => ({
        label: document.querySelector("main h1, .cu-topbar strong")
          ?.textContent,
        title: document.querySelector("main")?.innerText?.trim().slice(0, 85),
        width: document.documentElement.scrollWidth,
        height: document.documentElement.scrollHeight,
        over: [
          ...document.querySelectorAll(
            "body :is(input,select,button,tbody,article,label)",
          ),
        ]
          .filter(
            (n) =>
              n.getBoundingClientRect().right > innerWidth + 2 &&
              n.clientWidth > 0,
          )
          .slice(0, 4)
          .map((n) => n.className.slice(0, 55)),
      }));
    Object.assign(row, await info());
    if (row.width > width) row.errors.push("overflow");
    if (!opts.includes("noimg"))
      await p.screenshot({
        path: dst + "/" + scene.replace(":", "-") + ".png",
      });
    if (opts.includes("axe")) {
      await p.addScriptTag({
        path: createRequire(import.meta.url).resolve("axe-core/axe.min.js"),
      });
      row.axe = await p.evaluate(async () => {
        const audit = await axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa"] },
        });
        return audit.violations.map((x) => [
          x.id,
          x.nodes.length,
          x.nodes
            .slice(0, 3)
            .map((y) => [y.target, y.failureSummary.slice(0, 160)]),
        ]);
      });
    }
    console.log(
      scene,
      row.label,
      row.width,
      row.axe?.map((x) => x[0] + ":" + x[1]).join(" "),
      row.errors.join(" "),
    );
  } catch (e) {
    row.errors.push(e.message.slice(0, 180));
    console.log("ERROR", scene, row.errors);
  } finally {
    await ctx.close();
  }
}
try {
  for (let i = 0; i < scenes.length; i += 4) {
    await Promise.all(scenes.slice(i, i + 4).map(shot));
    await writeFile(dst + "/index.json", JSON.stringify(results, null, 2));
  }
} finally {
  await browser.close();
}

if (results.some((r) => r.errors.length || r.axe?.length)) process.exitCode = 1;
