import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire(import.meta.url);
const pw = require(process.env.R26_PLAYWRIGHT || "playwright");
export const root = process.env.R26_TMP;
if (!root || !fs.existsSync(root + "/store/r5.sqlite"))
  throw Error("Expected an isolated R26 fixture");
const ports = Object.fromEntries(
  process.env.R26_PORTS.trim()
    .split("\n")
    .map((l) => l.split("=")),
);
const local = (port) => {
  if (!/^\d{1,5}$/.test(port)) throw Error("Expected loopback port");
  return "http://127.0.0.1:" + port;
};
export const api = local(ports.apiport);
export const fixture = JSON.parse(
  fs.readFileSync(root + "/store/access.json", "utf8"),
);
export const cases = {
  admin: ["deal", "dealroom"],
  editor: ["bid", "bidroom"],
  finance: ["service", "terms"],
  legal: ["service", "terms"],
  delivery: ["service", "terms"],
  manager: ["service", "terms"],
  service: ["service", "fulfilment"],
  backup: ["service", "fulfilment"],
};
export async function launch(engine = "chromium") {
  return await pw[engine].launch({
    headless: true,
    ...(engine === "chromium" && {
      executablePath: process.env.R26_CHROME,
      args: [
        "--disable-background-networking",
        "--disable-sync",
        "--no-first-run",
        "--disable-extensions",
      ],
    }),
  });
}
export async function open(b, role, params = {}, existing) {
  const {
    width = 1440,
    height = 960,
    dark = false,
    touch = false,
    en = false,
    project = cases[role][0],
    tool = cases[role][1],
    tab = "collaboration",
  } = params;
  const home = local(params.baseline ? ports.oldport : ports.webport);
  const ctx =
    existing ||
    (await b.newContext({
      viewport: { width, height },
      colorScheme: dark ? "dark" : "light",
      hasTouch: touch,
      isMobile: touch,
      locale: "zh-CN",
      timezoneId: "Asia/Shanghai",
      reducedMotion: "reduce",
    }));
  const p = await ctx.newPage();
  const faults = [];
  p.setDefaultTimeout(5500);
  p.on("pageerror", (e) => faults.push(e.name));
  await p.route("**/*", (r) => {
    const u = new URL(r.request().url());
    return [home, api].includes(u.origin) &&
      !/wechat|weixin|collector|miniapp/i.test(u.pathname)
      ? r.continue()
      : r.abort();
  });
  const q = {
    space: fixture.space,
    tab,
    ...(tab === "collaboration" ? { tool } : {}),
    ...(tab === "business" && tool === "library"
      ? { section: "history", tool } : {}),
    ...(project && { opportunityId: fixture.projects[project] }),
  };
  await p.goto(home + "/commercial?" + new URLSearchParams(q), {
    waitUntil: "domcontentloaded",
    timeout: 18000,
  });
  await p.waitForSelector(".r21-language:enabled");
  if (en) await p.click(".r21-language");
  await p.fill("[autocomplete=username]", fixture[role].username);
  await p.fill("input[type=password]", fixture[role].password);
  await p
    .getByRole("button", { name: en ? "Sign in" : "登录", exact: true })
    .click();
  await p.waitForSelector(".r21-root main h1, .cu-topbar", { timeout: 13000 });
  await p.waitForLoadState("networkidle", { timeout: 6000 }).catch(() => {});
  await p.evaluate(() => document.fonts.ready);
  return { ctx, p, faults };
}
