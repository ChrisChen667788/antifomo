// Run from the repository root with the backend virtualenv, node dependencies and Chrome installed.
import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import fs from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import puppeteer from "puppeteer-core";
import { signInFromForm } from "./r5_browser_signin.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const python = path.join(root, "backend/.venv311/bin/python");
const run = promisify(execFile);
const destination = "output/r18/radar/ui";
const stage = await fs.realpath(
  await fs.mkdtemp(path.join(os.tmpdir(), "af-pipeline-")),
);
assert(path.basename(stage).startsWith("af-pipeline-"));
const target = path.join(stage, "report");
const fixtureDir = path.join(stage, "fixture");
const webDir = path.join(stage, "web");
const servers = [];
let browser;
let api;
let web;
async function freePort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) =>
    socket.once("error", reject).listen(0, "127.0.0.1", resolve),
  );
  const port = socket.address().port;
  await new Promise((resolve) => socket.close(resolve));
  return port;
}

async function start(command, args, cwd, env, ready) {
  const server = spawn(command, args, {
    cwd,
    env,
    detached: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  servers.push(server);
  let log = "";
  for (const stream of [server.stdout, server.stderr])
    stream.on("data", (chunk) => {
      log = (log + chunk).slice(-1600);
    });
  const deadline = Date.now() + 120000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await fetch(ready, { signal: AbortSignal.timeout(18000) })).ok)
        return;
    } catch {
      /* Wait for a fresh app build. */
    }
    await delay(250);
  }
  throw new Error(
    "Isolated service failed to start. Last activity: " + log.length + " bytes",
  );
}

async function button(page, label, selector = "button") {
  const handle = await page.waitForFunction(
    (text, selector) =>
      [...document.querySelectorAll(selector)].find(
        (el) =>
          el.textContent.trim() === text &&
          el.getClientRects().length &&
          !el.disabled,
      ),
    {},
    label,
    selector,
  );
  await handle.asElement().focus();
  await page.keyboard.press("Enter");
  await handle.dispose();
}

async function serve() {
  const apiPort = await freePort();
  let webPort = await freePort();
  while (webPort === apiPort) webPort = await freePort();
  api = "http://127.0.0.1:" + apiPort;
  web = "http://127.0.0.1:" + webPort;
  const env = {
    ...process.env,
    COMMERCIAL_TEAM_MODE: "true",
    WECHAT_AGENT_AUTO_START: "false",
    PENDING_ITEM_RECOVERY_ENABLED: "false",
    RESEARCH_JOB_WORKER_ENABLED: "false",
    DATABASE_URL: "sqlite:///" + path.join(fixtureDir, "team.sqlite"),
    LLM_PROVIDER: "mock",
    STRATEGY_LLM_PROVIDER: "mock",
    COMMERCIAL_MEMORY_CONFIG_PATH: "",
    LANGCHAIN_TRACING_V2: "false",
    LANGSMITH_TRACING: "false",
    NEXT_TELEMETRY_DISABLED: "1",
    NEXT_PUBLIC_API_BASE_URL: api,
    COMMERCIAL_CORS_ORIGINS: web,
    NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES: "*",
  };
  await fs.mkdir(target, { recursive: true });
  await fs.mkdir(webDir);
  for (const name of [
    "src",
    "public",
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "next.config.ts",
    "postcss.config.mjs",
  ]) {
    await fs.cp(path.join(root, name), path.join(webDir, name), {
      recursive: true,
    });
  }
  const nextConfig = path.join(webDir, "next.config.ts");
  const source = await fs.readFile(nextConfig, "utf8");
  await fs.writeFile(
    nextConfig,
    source.replace(
      "const nextConfig: NextConfig = {",
      "const nextConfig: NextConfig = { devIndicators: false,",
    ),
  );
  await fs.symlink(
    path.join(root, "node_modules"),
    path.join(webDir, "node_modules"),
    "dir",
  );
  const next = path.join(webDir, "node_modules/next/dist/bin/next");
  await Promise.all([
    start(
      process.execPath,
      [next, "dev", "--webpack", "-H", "127.0.0.1", "-p", String(webPort)],
      webDir,
      env,
      web + "/commercial",
    ),
    run(python, [path.join(root, "scripts/r18_radar_fixture.py"), fixtureDir], {
      cwd: root,
      env,
      timeout: 180000,
    }),
  ]);
  await start(
    python,
    [
      "-m",
      "uvicorn",
      "app.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      String(apiPort),
    ],
    path.join(root, "backend"),
    env,
    api + "/healthz",
  );

  await fs.writeFile(
    path.join(stage, "urls.json"),
    JSON.stringify({ api, web }),
  );
  console.log("Isolated services ready", stage, api, web);
}
async function stop() {
  if (browser) await browser.close();
  for (const server of servers)
    if (server.exitCode === null)
      try {
        process.kill(-server.pid, "SIGTERM");
      } catch {
        /* exited */
      }
  await fs.rm(stage, { recursive: true, force: true, maxRetries: 4 });
}
async function trial() {
  const env = JSON.parse(
    await fs.readFile(path.join(stage, "urls.json"), "utf8"),
  );
  api = env.api;
  web = env.web;
  for (const origin of [api, web])
    assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
  const fixture = JSON.parse(
    await fs.readFile(path.join(fixtureDir, "synthetic-access.json"), "utf8"),
  );
  const report = { checks: [], errors: [], widths: [] };
  browser = await puppeteer.launch({
    headless: true,
    args: [
      "--disable-background-networking",
      "--disable-sync",
      "--no-first-run",
      "--disable-extensions",
    ],
    executablePath:
      process.env.CHROME_PATH ??
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  });
  async function open(tab, actor) {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    page.setDefaultTimeout(20000);
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: "light" },
    ]);
    await page.setViewport({ width: 1440, height: 990 });
    await page.setRequestInterception(true);
    page.on("request", (request) => {
      const uri = new URL(request.url());
      const allowed =
        [api, web].includes(uri.origin) ||
        ["data:", "blob:", "about:"].includes(uri.protocol);
      void (allowed ? request.continue() : request.abort());
    });
    page.on("pageerror", (e) => report.errors.push(e.name));
    await page.goto(
      web +
        "/commercial?" +
        new URLSearchParams({
          space: fixture.space_id,
          tab,
        }),
      { waitUntil: "domcontentloaded", timeout: 60000 },
    );
    const { username, password } = fixture.accounts[actor];
    await signInFromForm(page, username, password);
    await delay(1200);
    return page;
  }
  async function focus(page, selector) {
    await page.waitForSelector(selector, { visible: true });
    await page.$eval(selector, (node) =>
      node.scrollIntoView({ block: "center" }),
    );
  }
  async function snap(page, name, check) {
    await page.waitForFunction(
      (t) => document.body.innerText.includes(t),
      {},
      check,
    );
    await delay(240);
    await page.screenshot({ path: path.join(target, name + ".png") });
    const dimensions = await page.evaluate(() => [
      window.innerWidth,
      document.documentElement.scrollWidth,
    ]);
    console.log(name, dimensions);
    report.checks.push(name);
    report.widths.push(dimensions);
    assert(dimensions[1] <= dimensions[0] + 1, name + " horizontal overflow");
  }
  const page = await open("intelligence", "owner");
  try {
    await button(page, "赛道监测");
    await button(page, "跨订阅核读");
    await page.waitForSelector('[aria-label="核读清单"]');
    await page.$eval(".af-monitor", (el) =>
      el.scrollIntoView({ block: "start" }),
    );
    await page.select('select:has(option[value="secondary"])', "secondary");
    await snap(page, "secondary", "导出脱敏表 · 2 条");
    await button(page, "查漏 · 未命中原文");
    await page.waitForSelector('[aria-label="核读清单"]');
    await snap(page, "recheck", "发现 2 份软件交付线索");
    const openRow = async (title) => {
      const row = await page.waitForFunction(
        (t) =>
          [...document.querySelectorAll("article button")].find((el) =>
            el.textContent.includes(t),
          ),
        {},
        title,
      );
      await row.asElement().focus();
      await page.keyboard.press("Enter");
    };
    await openRow("政务服务工单分派");
    await snap(page, "proof", "须回原文核对范围与时点");
    await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 2 });
    await focus(page, 'article button[aria-expanded="true"]');
    await snap(page, "proof-mobile", "须回原文核对范围与时点");
    await page.setViewport({ width: 1440, height: 990, deviceScaleFactor: 1 });
    await button(page, "返回订阅");
    await button(page, "英国公告预检");
    const sample = {
      notice: "001234-2026",
      process: "ocds-abcdef-6789",
      title: "Synthetic government procurement",
      published: "2026-01-01T02:00:00+00:00",
      lot: "A",
      subject: "Customer support software",
      stage: "invitation",
      own: ["48000000"],
      shared: ["72000000"],
      unmapped: 0,
      enquiry: "2030-01-01T00:00:00+00:00",
      deadline: "2030-02-01T00:00:00+00:00",
    };
    const file = path.join(stage, "preview.json");
    await fs.writeFile(
      file,
      JSON.stringify({
        schema: "af-fts-1",
        source_sha256: "a".repeat(64),
        collected: "2026-12-18T00:00:00+00:00",
        rows: [
          sample,
          { ...sample, lot: "B", subject: "Servers", own: ["30200000"] },
          {
            ...sample,
            notice: "001236-2026",
            stage: "update",
            published: "2026-01-05T02:00:00+00:00",
            deadline: "2030-02-09T00:00:00+00:00",
          },
        ],
      }),
    );
    const input = await page.waitForSelector(
      'section[aria-label="英国公开采购预检"] input[type=file]',
    );
    await input.uploadFile(file);
    await openRow("Customer support software");
    await page.$eval(".af-monitor", (el) =>
      el.scrollIntoView({ block: "start" }),
    );
    await snap(page, "public-preview", "新版未列本包");
    await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 2 });
    await focus(page, 'article button[aria-expanded="true"]');
    await snap(page, "public-preview-mobile", "响应时间有变化");
    await fs.writeFile(
      path.join(target, "radar.json"),
      JSON.stringify(report, null, 2) + "\n",
    );
    assert.deepEqual(report.errors, []);
  } catch (e) {
    await fs.cp(target, path.join(root, destination, "partial"), {
      recursive: true,
    });
    console.log(
      (await page.evaluate(() => document.body.innerText)).slice(-1300),
    );
    throw e;
  }
}
try {
  await serve();
  await trial();
  await fs.cp(target, path.join(root, destination), { recursive: true });
} finally {
  await stop();
}
