// Run from the repository root with the backend virtualenv, node dependencies and Chrome installed.
import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import puppeteer from "puppeteer-core";
import { signInFromForm } from "./r5_browser_signin.mjs";

import { setup, roles } from "./r15_evidence_fixture.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const probe = process.argv.includes("--probe"); // Observe the old page, never mark a probe as accepted.
const destination = path.join(root, "docs/r15/runs/2.141.1-ui", probe ? "preview" : "acceptance");
const python = path.join(root, "backend/.venv311/bin/python");
const stage = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), "af-skill-ui-")));
const target = path.join(stage, "report");
const webDir = path.join(stage, "web");
const fixtureDir = path.join(stage, "fixture");
const run = promisify(execFile);
const servers = [];
const report = {
  version: "2.141.1",
  accepted: false,
  probe,
  started: new Date().toISOString(),
  environment: "headless Chrome, isolated SQLite, authenticated loopback only",
  matrix: [],
  failures: [],
};
let browser;

let api;
let web;

async function freePort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) => socket.once("error", reject).listen(0, "127.0.0.1", resolve));
  const port = socket.address().port;
  await new Promise((resolve) => socket.close(resolve));
  return port;
}

async function start(command, args, cwd, env, ready) {
  const server = spawn(command, args, { cwd, env, detached: true, stdio: ["ignore", "pipe", "pipe"] });
  servers.push(server);
  let log = "";
  for (const stream of [server.stdout, server.stderr])
    stream.on("data", (chunk) => {
      log = (log + chunk).slice(-1600);
    });
  const deadline = Date.now() + 120000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await fetch(ready, { signal: AbortSignal.timeout(18000) })).ok) return;
    } catch {
      /* Wait for a fresh app build. */
    }
    await delay(250);
  }
  throw new Error("Isolated service failed to start. Last activity: " + log.length + " bytes");
}

async function button(page, label, selector = "button") {
  const handle = await page.waitForFunction(
    (text, selector) =>
      [...document.querySelectorAll(selector)].find(
        (el) => el.textContent.trim() === text && el.getClientRects().length && !el.disabled,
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
    (text) => [...document.querySelectorAll("label.cu-label")].some((el) => el.innerText.trim().startsWith(text)),
    {},
    prefix,
  );
  return page.evaluate(
    (text, value) => {
      const el = [...document.querySelectorAll("label.cu-label")]
        .find((label) => label.innerText.trim().startsWith(text))
        .querySelector("input,textarea,select");
      const oldValue = el.value;
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, value);
      el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
      return oldValue;
    },
    prefix,
    value,
  );
}

async function post(page, suffix, label) {
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith(suffix)),
    button(page, label),
  ]);
  const result = await response.json();
  assert.ok(response.ok(), label + " " + response.status());
  return result;
}

async function screenshot(page, name, marker) {
  await page.evaluate((marker) => {
    const el = [...document.querySelectorAll("h2,h3,h4,summary,legend,p,span")].find(
      (n) => n.innerText?.trim() === marker && n.getClientRects().length,
    );
    if (!el) throw Error("Missing marker " + marker);
    el.scrollIntoView({ block: "start" });
    for (let parent = el.parentElement; parent; parent = parent.parentElement) {
      if (parent.scrollTop > 0) parent.scrollTop = Math.max(0, parent.scrollTop - 108);
    }
  }, marker);
  await delay(250);
  await page.screenshot({ path: path.join(target, name + ".png") });
}

async function trial() {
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
    await fs.cp(path.join((probe && process.env.R15_BASELINE_WEB) || root, name), path.join(webDir, name), {
      recursive: true,
    });
  }
  report.snapshot = {};
  for (const unit of ["memory-panel.tsx", "memory-sources.tsx"]) {
    report.snapshot[unit] = createHash("sha256")
      .update(await fs.readFile(path.join(webDir, "src/components/commercial", unit)))
      .digest("hex");
  }
  await fs.symlink(path.join(root, "node_modules"), path.join(webDir, "node_modules"), "dir");
  const next = path.join(webDir, "node_modules/next/dist/bin/next");
  await Promise.all([
    start(
      process.execPath,
      [next, "dev", "--webpack", "-H", "127.0.0.1", "-p", String(webPort)],
      webDir,
      env,
      web + "/commercial",
    ),
    run(python, [path.join(root, "scripts/r5_provision_team_browser.py"), "--directory", fixtureDir], {
      cwd: root,
      env,
      timeout: 180000,
    }),
  ]);
  await start(
    python,
    ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(apiPort)],
    path.join(root, "backend"),
    env,
    api + "/healthz",
  );
  const fixture = JSON.parse(await fs.readFile(path.join(fixtureDir, "synthetic-access.json"), "utf8"));
  const { projects, call, approve, restrict, denials, signals } = await setup(api, fixture, probe ? 1 : 4);
  report.signals = signals;
  report.denials = denials;
  console.log("primary sources ready", signals);
  browser = await puppeteer.launch({
    headless: true,
    userDataDir: path.join(stage, "profile"),
    args: ["--disable-background-networking", "--disable-sync", "--no-first-run", "--disable-extensions"],
    executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  });
  report.browser = await browser.version();
  const route = (project) =>
    web +
    "/commercial?" +
    new URLSearchParams({
      space: fixture.space_id,
      tab: "business",
      opportunityId: project.id,
    });
  const list = 'section[aria-label="当前范围经验记录"]';
  async function enter(page) {
    await page.waitForSelector(".cu-project-index summary", { visible: true });
    await page.click(".cu-project-index summary");
    await page.click('[data-return-focus="index-memory"]');
    await page.waitForFunction(() => document.body.innerText.includes("本地经验基线"));
    assert.equal(
      await page.$eval('nav[aria-label="经验使用范围"] button[aria-pressed="true"]', (b) => b.innerText.trim()),
      "团队已审阅经验",
    );
  }
  async function open(project, actor, width = 1440) {
    const context = await browser.createBrowserContext();
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.setViewport({ width, height: width === 390 ? 844 : 990 });
    await page.setRequestInterception(true);
    page.on("request", (req) => {
      const uri = new URL(req.url());
      const allowed = [api, web].includes(uri.origin) || ["data:", "blob:", "about:"].includes(uri.protocol);
      void (allowed ? req.continue() : req.abort());
    });
    page.on("pageerror", (e) => report.failures.push({ actor, type: e.name }));
    await page.goto(route(project), { waitUntil: "domcontentloaded", timeout: 45000 });
    const { username, password } = fixture.accounts[actor];
    await signInFromForm(page, username, password);
    await enter(page);
    return page;
  }

  async function create(project, actor, index) {
    const [label, query, steps, handoff] = roles[actor];
    const reviewer = index % 2 === 0 ? "owner" : "product";
    const page = await open(project, actor);
    console.log("create", project.key, actor);
    const marker = project.key + "-" + label + "合成卡";
    await button(page, "整理经验候选");
    await fill(page, "候选类型", "role_skill");
    await fill(page, "适用岗位", label);
    await fill(page, "适用情形", query + "，" + marker);
    await fill(page, "办理步骤", steps);
    await fill(page, "交给下一岗", handoff);
    await page.waitForFunction(
      (title) => [...document.querySelectorAll("fieldset label")].some((el) => el.innerText.includes(title)),
      {},
      project.title,
    );
    await page.evaluate((title) => {
      const choices = [...document.querySelectorAll("fieldset label")].filter((el) =>
        el.querySelector("input[type=checkbox]"),
      );
      if (choices.length !== 1 || !choices[0].innerText.includes(title))
        throw new Error("Unexpected source selection");
      choices[0].querySelector("input").click();
    }, project.title);
    assert.equal(
      await page.evaluate(
        () => [...document.querySelectorAll("button")].find((b) => b.innerText === "保存为经验候选").disabled,
      ),
      true,
    );
    await fill(page, "停止或转人工", "缺少当前项目依据时交项目负责人复核");
    if (!index) await screenshot(page, "01-author", "候选类型");
    const [card] = await Promise.all([
      post(page, "/candidates", "保存为经验候选"),
      page.waitForResponse(
        (r) => new URL(r.url()).pathname.endsWith("/receipt") && r.request().method() === "GET" && r.ok(),
      ),
    ]);
    assert.equal(card.kind, "procedure");
    assert.equal(card.destination, "local");
    assert.equal(card.audience, "project");
    assert.equal(card.project_id, project.id);
    assert.equal(card.source_refs.length, 1);
    assert.equal(card.source_refs[0].resource_id, project.proof.resource_id);
    await page.waitForNetworkIdle({ idleTime: 180, concurrency: 0 });
    const review = await post(page, "/review", "发起经验审阅");
    await page.waitForNetworkIdle({ idleTime: 220, concurrency: 0 });
    const command = await approve(project, actor, reviewer, card, review, index === 0 && !probe);
    await Promise.all([
      page.waitForResponse(
        (r) => new URL(r.url()).pathname.endsWith("/memories") && r.request().method() === "GET",
      ),
      button(page, "刷新经验与审阅状态"),
    ]);
    await page.waitForNetworkIdle({ idleTime: 180, concurrency: 0 });
    await button(page, "已批准");
    await page.waitForFunction(
      (list, marker) => document.querySelector(list)?.innerText.includes(marker),
      {},
      list,
      marker,
    );
    const x = { project, actor, label, reviewer, query, marker, card, command };
    const opened = await verify(page, x);
    const other = await call(reviewer === "owner" ? "product" : "sales", project.root());
    assert.ok(!other.items.some((item) => item.id === project.privateId));
    report.matrix.push({
      project: project.key,
      author: actor,
      reviewer,
      primary_revision: project.proof.revision,
      expected: project.proof.resource_id,
      opened,
      source_digest: project.proof.content_digest,
      missing_stop_blocked: true,
      default_local: true,
      private_hidden: true,
    });
    if (!index) await screenshot(page, "02-confirmed", "需要什么上下文或经验");
    await page.browserContext().close();
    console.log("verified", project.key, actor, reviewer);
    return x;
  }

  async function verify(page, x) {
    const { project, marker, query, card } = x;
    await fill(page, "需要什么上下文或经验", query);
    const result = await post(page, "/recall", "检索当前有权使用的经验");
    assert.equal(result.items[0]?.id, card.id);
    const item = result.items[0];
    assert.equal(item.source_refs[0].content_digest, project.proof.content_digest);
    assert.equal(item.retrieval_mode, "local_lexical");
    if (!probe) assert.ok(item.display_ttl_ms > 0 && item.display_ttl_ms <= 30000);
    await page.waitForFunction(
      (marker) => document.querySelector("blockquote")?.innerText.includes(marker),
      {},
      marker,
    );
    const [proof] = await Promise.all([
      page.waitForResponse(
        (res) =>
          new URL(res.url()).pathname === "/api/intelligence/evidence/" + project.proof.resource_id &&
          res.request().method() === "GET",
      ),
      button(page, "查看第 1 版原文", "blockquote button"),
    ]);
    assert.ok(proof.ok());
    const original = await proof.json();
    assert.equal(original.revision_id, project.proof.resource_id);
    assert.equal(original.content_digest, project.proof.content_digest);
    await page.waitForFunction(
      (excerpt) => document.querySelector("blockquote")?.innerText.includes(excerpt),
      {},
      project.excerpt,
    );
    assert.ok(!(await page.evaluate(() => document.body.innerText.includes("仅归本人-演练-"))));
    if (!probe) assert.equal(new URL(proof.url()).searchParams.get("memory_id"), card.id);
    return original.revision_id;
  }

  const matrix = [];
  for (const project of projects) {
    for (const actor of probe ? ["sales"] : Object.keys(roles)) {
      matrix.push(await create(project, actor, matrix.length));
    }
  }

  async function changeAccount(first, second) {
    const page = await open(first.project, first.actor);
    // Hold the actual successful reply after the request has crossed the server.
    // The view, the user session, permissions and API all run unmodified.
    await page.evaluate(() => {
      const original = window.fetch.bind(window);
      window.fetch = async (...args) => {
        const response = await original(...args);
        if (!window.held && new URL(response.url).pathname.endsWith("/memories/recall")) {
          if (response.status !== 200) throw new Error("Expected successful project recall");
          window.held = true;
          await new Promise((resolve) => {
            window.releaseRecall = resolve;
          });
          window.released = true;
        }
        return response;
      };
    });
    await fill(page, "需要什么上下文或经验", first.query);
    await button(page, "检索当前有权使用的经验");
    await page.waitForFunction(() => window.held);
    await button(page, "退出登录");
    await page.waitForSelector('input[autocomplete="username"]');
    // Simulate opening the second deep link in the same live browser document.
    // A full navigation here would discard the pending response before we can test it.
    await page.evaluate((href) => history.replaceState(history.state, "", href), route(second.project));
    const next = fixture.accounts[second.actor];
    await signInFromForm(page, next.username, next.password);
    await enter(page);
    await verify(page, second);
    await page.evaluate((marker) => {
      window.leaked = 0;
      const watch = new MutationObserver(() => {
        if (document.body.innerText.includes(marker)) window.leaked++;
      });
      watch.observe(document.body, { subtree: true, childList: true, characterData: true });
      window.releaseRecall();
    }, first.marker);
    await page.waitForFunction(() => window.released);
    await delay(600);
    const check = await page.evaluate(
      (oldText, newText) => ({
        cross_project: document.body.innerText.includes(oldText),
        current: document.querySelector("blockquote")?.innerText.includes(newText),
        stale_frames: window.leaked,
      }),
      first.marker,
      second.marker,
    );
    assert.deepEqual(check, { cross_project: false, current: true, stale_frames: 0 });
    const decisions = () => call("owner", "/api/reviews?space_id=" + fixture.space_id + "&limit=100");
    const original = await decisions();
    const status = await call(
      second.actor,
      second.project.root("/" + first.card.id + "/approve"),
      first.command,
      "POST",
      [403, 404, 409],
    );
    const final = await decisions();
    assert.deepEqual(final.map((x) => x.id).sort(), original.map((x) => x.id).sort());
    await page.browserContext().close();
    return {
      ...check,
      previous: first.project.key,
      current_project: second.project.key,
      old_submission: status,
      new_reviews: 0,
    };
  }

  async function offlineCheck(item) {
    const page = await open(item.project, "service", 390);
    await verify(page, item);
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    assert.ok(width <= 390, "Narrow screen page width " + width);
    await screenshot(page, "03-narrow", "需要什么上下文或经验");
    await page.setOfflineMode(true);
    await page.waitForFunction(
      (marker, excerpt) =>
        !navigator.onLine &&
        !document.body.innerText.includes(marker) &&
        !document.body.innerText.includes(excerpt),
      { timeout: 30000 },
      item.marker,
      item.project.excerpt,
    );
    const refreshButton = await page.evaluate(
      () =>
        [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "刷新经验与审阅状态")
          ?.disabled,
    );
    if (refreshButton === false) await button(page, "刷新经验与审阅状态");
    await delay(450);
    assert.equal(await page.evaluate((marker) => document.body.innerText.includes(marker), item.marker), false);
    await page.setOfflineMode(false);
    await page.browserContext().close();
    return {
      width,
      offline_hidden: true,
      refresh_kept_hidden: true,
      manual_refresh_available: refreshButton === false,
    };
  }

  async function lateCandidate(item) {
    // One extra *unreviewed* draft. This cannot count as an approved role card.
    const page = await open(item.project, "sa");
    const marker = "演练中的迟到候选正文";
    await button(page, "整理经验候选");
    await fill(page, "经验内容", marker);
    await page.evaluate((title) => {
      const source = [...document.querySelectorAll("fieldset label")].find((el) => el.innerText.includes(title));
      source.querySelector("input").click();
      const original = window.fetch.bind(window);
      window.fetch = async (...args) => {
        const res = await original(...args);
        if (new URL(res.url).pathname.endsWith("/memories/candidates") && res.ok) {
          // Drain the actual body before delaying delivery to the application.
          // Otherwise Chromium suspends Network.getResponseBody until release.
          const payload = await res.clone().json();
          window.lateCandidate = { id: payload.id, status: payload.status };
          await new Promise((resolve) => {
            window.releaseCandidate = resolve;
          });
        }
        return res;
      };
    }, item.project.title);
    await button(page, "保存为经验候选");
    await page.waitForFunction(() => window.releaseCandidate !== undefined);
    const pending = await page.evaluate(() => window.lateCandidate);
    assert.equal(pending.status, "candidate");
    await restrict(item.project);
    const rejected = await call("sa", item.project.root("/" + pending.id), undefined, "GET", [403, 404, 409]);
    const reload = page.waitForResponse(
      (r) => r.request().method() === "GET" && new URL(r.url()).pathname.endsWith("/memories"),
    );
    await page.evaluate((marker) => {
      window.lateLeaks = 0;
      const watcher = new MutationObserver(() => {
        if (document.body.innerText.includes(marker)) window.lateLeaks++;
      });
      watcher.observe(document.body, { childList: true, subtree: true, characterData: true });
      window.releaseCandidate();
    }, marker);
    const res = await reload;
    await delay(600);
    assert.equal(await page.evaluate(() => window.lateLeaks), 0);
    assert.equal(await page.evaluate((t) => document.body.innerText.includes(t), marker), false);
    await page.browserContext().close();
    return {
      extra_draft_approved: false,
      after_source_change: rejected,
      refreshed: res.status(),
      stale_frames: 0,
    };
  }

  async function idleCheck(x) {
    const recipient = await open(x.project, "sa");
    await verify(recipient, x);
    await recipient.evaluate(
      (list, marker) => {
        const card = [...document.querySelectorAll(list + " li button")].find((b) =>
          b.innerText.includes(marker),
        );
        if (!card) throw new Error("Source detail did not load");
        card.click();
      },
      list,
      x.marker,
    );
    await recipient.waitForFunction(
      () =>
        document.querySelector('button[aria-pressed="true"]') &&
        [...document.querySelectorAll('ul[aria-label="经验原件"]')].some((el) => !el.closest("blockquote")),
    );
    assert.equal(await recipient.evaluate(() => document.hidden), false);
    const visible = () =>
      recipient.evaluate(
        (marker, excerpt) =>
          document.body.innerText.includes(marker) || document.body.innerText.includes(excerpt),
        x.marker,
        x.project.excerpt,
      );
    assert.equal(await visible(), true);
    await recipient.evaluate(() => {
      window.switches = 0;
      document.addEventListener("visibilitychange", () => window.switches++);
      window.addEventListener("focus", () => window.switches++);
    });
    await restrict(x.project);
    const startAt = performance.now();
    const staleWrite = await call(
      "sales",
      x.project.root("/" + x.card.id + "/feedback"),
      { outcome: "useful", task_ref: "after-revocation" },
      "POST",
      [403, 404, 409],
    );
    console.log("rejected after revoke", staleWrite);
    let stale = await visible();
    const immediatelyVisible = stale;
    while (stale && performance.now() - startAt < 30200) {
      await delay(100);
      stale = await visible();
    }
    const elapsed = Math.round(performance.now() - startAt);
    const switches = await recipient.evaluate(() => window.switches);
    assert.equal(switches, 0, "Not an idle page");
    if (!probe) {
      await delay(1100);
      assert.equal(await visible(), false);
      assert.equal(await recipient.evaluate(() => Boolean(document.querySelector("blockquote"))), false);
      await recipient.screenshot({ path: path.join(target, "04-withdrawn.png") });
    }
    await recipient.browserContext().close();
    return {
      staleWrite,
      immediatelyVisible,
      visible_at_end: stale,
      observed_ms: elapsed,
      focus_or_visibility_changes: switches,
      hidden_within_30s: !stale && elapsed <= 30000,
    };
  }

  if (!probe) {
    assert.equal(report.matrix.length, 16);
    report.switched = await changeAccount(matrix[4], matrix[11]);
    console.log("account isolation", report.switched);
    report.late_candidate = await lateCandidate(matrix[4]);
    console.log("late candidate", report.late_candidate);
    report.offline = await offlineCheck(matrix[15]);
    console.log("offline", report.offline);
  }
  report.idle = await idleCheck(matrix[0]);
  console.log("idle", report.idle);
  if (!probe) {
    assert.ok(report.idle.hidden_within_30s);
    assert.deepEqual(report.failures, []);
    report.accepted = true;
  }
}

try {
  await trial();
  report.finished = new Date().toISOString();
  await fs.writeFile(path.join(target, "receipt.json"), JSON.stringify(report, null, 2) + "\n");
  await fs.mkdir(destination, { recursive: true });
  for (const name of (await fs.readdir(target)).sort()) {
    await fs.copyFile(path.join(target, name), path.join(destination, name));
  }
} finally {
  await browser?.close();
  for (const proc of servers) {
    try {
      process.kill(-proc.pid, "SIGTERM");
    } catch (e) {
      if (e.code !== "ESRCH") throw e;
    }
  }
  await fs.rm(stage, { recursive: true, force: true, maxRetries: 4 });
}
