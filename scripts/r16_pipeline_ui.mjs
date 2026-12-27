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
const external = process.env.R16_PIPELINE_STAGE;
const r22 = process.argv.includes("--project-team");
const regional = r22 || process.argv.includes("--regional-team");
const studio = regional || process.argv.includes("--workbench-review");
const outcomes = process.argv.includes("--outcomes");
const serviceReview = outcomes || process.argv.includes("--service-review");
const jointDiscovery = process.argv.includes("--joint-discovery");
const globalHandoff = process.argv.includes("--global-handoff");
const strategy = globalHandoff || process.argv.includes("--bid-strategy");
const meeting = process.argv.includes("--meeting");
const presales = studio || jointDiscovery || strategy || meeting || process.argv.includes("--presales");
const baseline = !strategy && !meeting && presales && process.argv.includes("--baseline");
const destination = r22 ? "output/r22/ui" : regional ? "output/r21/ui" : process.argv.includes("--duty") ? "output/r20/organization/ui" : process.argv.includes("--project-nav") ? "output/r20/project/ui" : globalHandoff ? "output/r20/global/ui" : studio ? "output/r20/ui" : outcomes ? "output/r19/service/ui" : jointDiscovery ? "output/r19/sales/ui" : serviceReview ? "output/r18/service/ui" : strategy ? "output/r18/presales/ui" : meeting ? "output/r17/presales/ui" : presales
  ? "output/r16/presales/" + (baseline ? "baseline" : "candidate")
  : "output/r16/pipeline-ui";
if (process.argv.includes("--attach") && !external)
  throw Error("Attach requires a running isolated environment");
const stage = await fs.realpath(
  external || (await fs.mkdtemp(path.join(os.tmpdir(), "af-pipeline-"))),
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

async function fill(page, prefix, value) {
  await page.waitForFunction(
    (text) =>
      [...document.querySelectorAll("label")].some((el) =>
        el.innerText.trim().startsWith(text),
      ),
    {},
    prefix,
  );
  return page.evaluate(
    (text, value) => {
      const el = [...document.querySelectorAll("label")]
        .find((label) => label.innerText.trim().startsWith(text))
        .querySelector("input,textarea,select");
      const oldValue = el.value;
      Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(el),
        "value",
      ).set.call(el, value);
      el.dispatchEvent(
        new Event(el.tagName === "SELECT" ? "change" : "input", {
          bubbles: true,
        }),
      );
      return oldValue;
    },
    prefix,
    value,
  );
}

async function post(page, suffix, label) {
  const [response] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith(suffix),
    ),
    button(page, label),
  ]);
  const result = await response.json();
  assert.ok(response.ok(), label + " " + response.status());
  return result;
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
    if (baseline && name === "src") {
      const { extractBaseline } = await import("./r16_presales_review.mjs");
      await extractBaseline(root, webDir);
      continue;
    }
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
    !external &&
      run(
        python,
        [
          path.join(root, "scripts/r16_pipeline_fixture.py"),
          fixtureDir,
          ...(presales ? ["--presales"] : []),
          ...(studio ? ["--workbench-review", "--joint-discovery"] : []),
          ...(meeting ? ["--meeting"] : []),
          ...(jointDiscovery ? ["--joint-discovery"] : []),
          ...(strategy ? ["--bid-strategy"] : []),
          ...(serviceReview ? ["--service-review"] : []),
          ...(outcomes ? ["--outcomes"] : []),
        ],
        {
          cwd: root,
          env,
          timeout: 180000,
        },
      ),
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
  if (!external)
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
  const data = JSON.parse(
    await fs.readFile(path.join(fixtureDir, "pipeline.json"), "utf8"),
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
  async function open(tab, actor, tool) {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    page.setDefaultTimeout(12000);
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
          ...(globalHandoff && tool === "overview"
            ? { opportunityId: data.project, section: "overview" }
            : tool
            ? { opportunityId: data.project, section: serviceReview ? "delivery" : "presales", tool }
            : {}),
        }),
      { waitUntil: "domcontentloaded", timeout: 60000 },
    );
    const { username, password } = fixture.accounts[actor];
    if (regional) {
      await page.waitForSelector(".r21-language:enabled");
      await page.click(".r21-language");
      await snap(page, "login", "Sign in");
    }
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
  if (presales || serviceReview) {
    const { review } = regional ? await import("./r21_team.mjs") : process.argv.includes("--duty") ? await import("./r20_duty.mjs") : process.argv.includes("--project-nav") ? await import("./r20_project.mjs") : globalHandoff ? await import("./r20_global_ui.mjs") : studio ? await import("./r20_workbench.mjs") : outcomes ? await import("./r19_outcomes.mjs") : jointDiscovery ? await import("./r19_sales_ui.mjs") : serviceReview ? await import("./r18_service_review.mjs") : strategy ? await import("./r18_bid_strategy.mjs") : meeting ? await import("./r17_bid_meeting.mjs") : await import("./r16_presales_review.mjs");
    await review({
      web,
      open,
      button,
      fill,
      focus,
      snap,
      post,
      fixture,
      data,
      report,
      baseline,
    });
    assert.deepEqual(report.errors, []);
    await fs.writeFile(
      path.join(target, "report.json"),
      JSON.stringify(report, null, 2) + "\n",
    );
    console.log(report);
    return;
  }
  // CASES
  const radar = await open("intelligence", "owner");
  await button(radar, "来源运营");
  const search = await radar.waitForFunction(() =>
    [...document.querySelectorAll("button")].find(
      (b) =>
        b.innerText.startsWith("深圳合成栏目") && b.innerText.includes("20"),
    ),
  );
  await search.asElement().focus();
  await radar.keyboard.press("Enter");
  await focus(radar, '[aria-label="栏目核验与补录"]');
  await snap(radar, "2.160.1-coverage", "本期目录最近读到正文");
  await button(radar, "重复 3");
  await snap(radar, "2.160.1-duplicate", "与下列目录项正文重复");
  await button(radar, "赛道监测");
  await button(radar, "新建订阅");
  await button(radar, "按行业补充词表", "summary");
  await fill(radar, "行业主题", "1");
  await fill(radar, "追加地区", "深圳");
  await button(radar, "追加到草稿");
  await snap(radar, "2.160.2-topics", "已在草稿中");
  assert.equal(
    await radar.evaluate(
      () =>
        [...document.querySelectorAll("label")]
          .find((e) => e.textContent.includes("赛道关键词"))
          .querySelector("input").value,
    ),
    "知识库，知识检索",
  );
  await radar.browserContext().close();
  const lead = await open("business", "owner", "firstVisit");
  await button(lead, "用六卡准备联访");
  const box = '[aria-label="六卡联访"] input[type="checkbox"]';
  await lead.waitForSelector(box);
  assert.equal((await lead.$$(box)).length, 6);
  await fill(lead, "本次标包", "01");
  await lead.focus(box);
  await lead.keyboard.press("Space");
  await fill(lead, "本次要促成什么决定", "确认试点和采购预算");
  await fill(lead, "最缺哪条信息", "验收负责人待核");
  await fill(lead, "谁来核实", fixture.accounts.sa.user_id);
  await button(lead, "还原一笔操作，安排另一岗跟进", "summary");
  await fill(lead, "联访协作人", fixture.accounts.sa.user_id);
  await fill(lead, "另一岗要交付的结果", "确认样本授权");
  await fill(lead, "客户答复", "暂不能提供原始数据。");
  await fill(lead, "待核假设", "内部假设可以现场验证");
  await fill(lead, "接手经办人", fixture.accounts.sales.user_id);
  await fill(lead, "下一步", "由销售约采购负责人");
  await fill(
    lead,
    "跟进期限",
    new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10) + "T14:30",
  );
  await button(lead, "生成一页联访单");
  const panel = '[aria-label="本次联访单预览"]';
  await focus(lead, panel);
  await snap(lead, "2.161.1-agenda", "缺少获准样本");
  await lead.setViewport({ width: 390, height: 844 });
  await focus(lead, panel);
  await snap(lead, "2.161.1-mobile", "谁有权决定采购");
  await lead.setViewport({ width: 1440, height: 990 });
  const result = await post(lead, "/meetings", "保存首访并分派");
  assert.equal(result.data.visit_sheet.lot_id, "01");
  assert.equal(result.data.visit_sheet.requires_sample, true);
  await lead.browserContext().close();
  const recipient = await open("business", "sa", "firstVisit");
  await button(recipient, "由销售约采购负责人 · 演练销售", "summary");
  await focus(recipient, '[aria-label="已保存联访单"]');
  await snap(recipient, "2.161.1-receiver", "验收负责人待核");
  await recipient.browserContext().close();
  const bid = await open("business", "owner", "responseBook");
  await fill(bid, "响应标包", data.bid);
  await bid.waitForFunction(() =>
    document.body.innerText.includes("标包 01 · 2 条要求"),
  );
  await focus(bid, '[aria-label="条款变更与复核"]');
  await snap(bid, "2.161.2-proof", "有效截止");
  await button(bid, "截标检查与签发");
  await focus(bid, '[aria-label="本版签发检查"]');
  await snap(bid, "2.161.2-review", "条款审阅人");
  await button(bid, "核读 Word 与 PDF");
  await focus(bid, '[aria-label="双格式核读"]');
  await snap(bid, "2.161.2-publication", "业务签发编号");
  assert.deepEqual(report.errors, []);
  await fs.writeFile(
    path.join(target, "report.json"),
    JSON.stringify(report, null, 2),
  );
  console.log(report);
}
try {
  if (!process.argv.includes("--attach")) await serve();
  if (process.argv.includes("--serve")) {
    await new Promise((resolve) => {
      process.once("SIGTERM", resolve);
      process.once("SIGINT", resolve);
    });
  } else {
    await trial();
    if (!external)
      await fs.cp(target, path.join(root, destination), {
        recursive: true,
      });
  }
} finally {
  await stop();
}
