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
// R15 reuses the R14 browser journey, while keeping the historical output directory separate.
const r15 = process.argv.includes("--r15");
const target = path.resolve(process.argv.slice(2).find(arg => arg !== "--r15") ?? path.join(root, r15 ? "docs/r15/ui" : "docs/r14/ui"));
const python = path.join(root, "backend/.venv311/bin/python");
const stage = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), "af-skill-ui-")));
const webDir = path.join(stage, "web");
const fixtureDir = path.join(stage, "fixture");
const run = promisify(execFile);
const servers = [];
const report = { started: new Date().toISOString(), environment: "headless Chrome, isolated SQLite, authenticated loopback only", roles: {}, operations: [], failures: [] };
let browser;
let current;
let api;
let web;

async function freePort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) => socket.once("error", reject).listen(0, "127.0.0.1", resolve));
  const port = socket.address().port;
  await new Promise(resolve => socket.close(resolve));
  return port;
}

async function start(command, args, cwd, env, ready) {
  const server = spawn(command, args, { cwd, env, detached: true, stdio: ["ignore", "pipe", "pipe"] });
  servers.push(server);
  let log = "";
  for (const stream of [server.stdout, server.stderr]) stream.on("data", chunk => { log = (log + chunk).slice(-1600); });
  const deadline = Date.now() + 120000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await fetch(ready, { signal: AbortSignal.timeout(18000) })).ok) return;
    } catch { /* Wait for a fresh app build. */ }
    await delay(250);
  }
  throw new Error("Local service failed to start " + log);
}

async function button(page, label, selector = "button") {
  current = page;
  const handle = await page.waitForFunction((text, selector) => [...document.querySelectorAll(selector)]
    .find(el => el.textContent.trim() === text && el.getClientRects().length && !el.disabled), {}, label, selector);
  await handle.asElement().click();
  await handle.dispose();
}

async function fill(page, prefix, value) {
  current = page;
  await page.waitForFunction(text => [...document.querySelectorAll("label.cu-label")]
    .some(el => el.innerText.trim().startsWith(text)), {}, prefix);
  return page.evaluate((text, value) => {
    const el = [...document.querySelectorAll("label.cu-label")].find(label => label.innerText.trim().startsWith(text))
      .querySelector("input,textarea,select");
    const oldValue = el.value;
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, value);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
    return oldValue;
  }, prefix, value);
}

async function post(page, suffix, label) {
  current = page;
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith(suffix)),
    button(page, label),
  ]);
  const result = await response.json();
  console.log(label, response.status());
  report.operations.push({ label, status: response.status(), inProject: Boolean(new URL(response.url()).searchParams.has("project_id")) });
  assert.ok(response.ok(), label + " " + response.status());
  return result;
}

async function screenshot(page, name, marker) {
  current = page;
  await page.evaluate(marker => {
    const el = [...document.querySelectorAll("h2,h3,h4,summary,legend,p,span")]
      .find(n => n.innerText?.trim() === marker && n.getClientRects().length);
    if (!el) throw Error("Missing marker " + marker);
    el.scrollIntoView({ block: "start" });
    for(let parent=el.parentElement;parent;parent=parent.parentElement) {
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
    ...process.env, COMMERCIAL_TEAM_MODE: "true", WECHAT_AGENT_AUTO_START: "false",
    PENDING_ITEM_RECOVERY_ENABLED: "false", RESEARCH_JOB_WORKER_ENABLED: "false",
    DATABASE_URL: "sqlite:///" + path.join(fixtureDir, "team.sqlite"),
    LLM_PROVIDER: "mock", STRATEGY_LLM_PROVIDER: "mock", COMMERCIAL_MEMORY_CONFIG_PATH: "",
    LANGCHAIN_TRACING_V2: "false", LANGSMITH_TRACING: "false", NEXT_TELEMETRY_DISABLED: "1",
    NEXT_PUBLIC_API_BASE_URL: api, COMMERCIAL_CORS_ORIGINS: web,
    NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES: "*",
  };
  await fs.mkdir(target, { recursive: true });
  await fs.mkdir(webDir);
  for (const name of ["src", "public", "package.json", "package-lock.json", "tsconfig.json", "next.config.ts", "postcss.config.mjs"]) {
    await fs.cp(path.join(root, name), path.join(webDir, name), { recursive: true });
  }
  const production = process.env.R14_UI_BUILD === "production";
  if (production && process.platform === "darwin") {
    await run("cp", ["-cR", path.join(root, "node_modules"), path.join(webDir, "node_modules")]);
  } else if (production) {
    await fs.cp(path.join(root, "node_modules"), path.join(webDir, "node_modules"), {
      recursive: true, mode: fs.constants.COPYFILE_FICLONE, verbatimSymlinks: true,
    });
  } else {
    await fs.symlink(path.join(root, "node_modules"), path.join(webDir, "node_modules"), "dir");
  }
  const next = path.join(webDir, "node_modules/next/dist/bin/next");
  report.web = production ? "production" : "development webpack";
  if (production) await run(process.execPath, [next, "build"], { cwd: webDir, env, timeout: 240000 });
  await Promise.all([
    start(process.execPath, [next, ...(production ? ["start"] : ["dev", "--webpack"]), "-H", "127.0.0.1", "-p", String(webPort)], webDir, env, web + "/commercial"),
    run(python, [path.join(root, "scripts/r5_provision_team_browser.py"), "--directory", fixtureDir], { cwd: root, env, timeout: 180000 }),
  ]);
  await start(python, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(apiPort)], path.join(root, "backend"), env, api + "/healthz");
  const fixture = JSON.parse(await fs.readFile(path.join(fixtureDir, "synthetic-access.json"), "utf8"));
  // The standard fixture's .invalid links are deliberately suppressed by SafeSourceLink.
  // Use a second synthetic announcement with a reserved .example domain to test link presentation.
  const headers = { "Content-Type": "application/json" };
  async function seed(pathname, body) {
    const res = await fetch(api + pathname, { method: "POST", headers, body: JSON.stringify(body) });
    assert.ok(res.ok, pathname + " " + res.status);
    return res.json();
  }
  const {username, password, user_id} = fixture.accounts.owner;
  const session = await seed("/api/commercial/auth/login", {username, password});
  headers.Authorization = "Bearer " + session.access_token;
  const space_id = fixture.space_id;
  const url = "https://warehouse.example/notice";
  const source = await seed("/api/intelligence/sources", {
    space_id, name: "合成验收公告来源", entry_url: url, approved_domains: ["warehouse.example"],
    authorization_ref: "synthetic", kind: "procurement", status: "active",
    collection_method: "authorized_import", idempotency_key: "ui-source",
  });
  const imported = await seed("/api/intelligence/sources/" + source.id + "/imports", {
    url, title: "合成仓储样本核验公告", body: "采购人：演练仓储公司。项目编号：WH-82。需求：核对样本字段和验收负责人，验收口径待书面确认。",
    authorization_ref: "synthetic", idempotency_key: "ui-notice",
  });
  const signal_id = imported.signals[0].id;
  if (r15) {
    // SQLite creation timestamps have one-second resolution. Ensure all decoys are strictly newer.
    await delay(1100);
    for (let i = 0; i < 105; i++) {
      await seed("/api/intelligence/sources/" + source.id + "/imports", {
        url: url + "/" + i, title: "库存演练公告 " + i, body: "采购人：模拟公司。项目编号：DECOY-" + i + "。需求：仓储设备。",
        authorization_ref: "synthetic", idempotency_key: "ui-decoy-" + i,
      });
    }
    const recent = await (await fetch(api + "/api/intelligence/signals?space_id=" + space_id, {headers})).json();
    report.sources = { added: 105, pageSize: recent.length, inRecent: recent.some(row => row.id === signal_id) };
    console.log("project source", report.sources);
    assert.equal(report.sources.inRecent, false);
  }
  const account = await seed("/api/commercial/accounts", {
    space_id, name: "样本仓储公司（演练）", signal_ids: [signal_id], idempotency_key: "ui-account",
  });
  const opportunity = await seed("/api/commercial/opportunities", {
    space_id, account_id: account.id, signal_id, title: "仓储知识库样本核验（演练）", owner_id: user_id,
    next_action: "核对样本字段", reason: "演练验收公告", idempotency_key: "ui-opportunity",
  });
  await fetch(api + "/api/commercial/auth/logout", {method: "POST", headers});
  const params = new URLSearchParams({ space: fixture.space_id, tab: "business", opportunityId: opportunity.id });
  browser = await puppeteer.launch({ headless: true, userDataDir: path.join(stage, "profile"),
    executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" });
  report.browser = await browser.version();
  async function open(role, width = 1440, directReview = false) {
    const context = await browser.createBrowserContext();
    const page = await context.newPage();
    current = page;
    await page.setViewport({ width, height: width === 390 ? 844 : 1000 });
    page.setDefaultTimeout(12000);
    await page.setRequestInterception(true);
    page.on("request", req => {
      const url = new URL(req.url());
      const permitted = [web, api].includes(url.origin) || ["about:", "data:", "blob:"].includes(url.protocol);
      void (permitted ? req.continue() : req.abort());
    });
    page.on("pageerror", e => report.failures.push({role, type: e.name}));
    const path = directReview ? new URLSearchParams({space: fixture.space_id, tab: "drafts"}) : params;
    let memoryReads = 0;
    page.on("response", res => {
      if (res.request().method() === "GET" && new URL(res.url()).pathname.includes("/memories")) memoryReads++;
    });
    await page.goto(web + "/commercial?" + path, { waitUntil: "networkidle2", timeout: 45000 });
    const account = fixture.accounts[role];
    await signInFromForm(page, account.username, account.password);
    console.log("Signed in", role);
    if (directReview) {
      await page.waitForFunction(() => document.body.innerText.includes("阅读待审内容"));
      report.roles[role] = { direct_to_review_queue: true, before_decision_memory_reads: memoryReads };
      return page;
    }
    await page.waitForSelector(".cu-project-index summary", { visible: true });
    await page.click(".cu-project-index summary");
    await page.click('[data-return-focus="index-memory"]');
    await page.waitForFunction(() => document.body.innerText.includes("本地经验基线"));
    report.roles[role] = await page.evaluate(() => ({
      viewport: innerWidth, width: document.documentElement.scrollWidth,
      selected_scope: document.querySelector('nav[aria-label="经验使用范围"] button[aria-pressed="true"]').textContent,
      provider_disabled: document.querySelector('section[aria-label="查找当前可用经验"] input[type=checkbox]').disabled,
      project_lookup: new URL(location).searchParams.get("tool") === "memory",
    }));
    return page;
  }

  const author = await open("sa");
  await button(author, "整理经验候选");
  await fill(author, "候选类型", "role_skill");
  await fill(author, "适用岗位", "交付");
  await fill(author, "适用情形", "仓储知识库项目交接，需核对样本依据");
  const steps = "先核对公告项目编号与采购人，再确认样本字段和验收负责人。";
  await fill(author, "办理步骤", steps);
  await author.evaluate(() => [...document.querySelectorAll("fieldset label")]
    .find(el => el.innerText.includes("合成仓储样本核验公告")).querySelector("input").click());
  report.incomplete_blocked = await author.evaluate(() => [...document.querySelectorAll("button")].find(b => b.innerText === "保存为经验候选").disabled);
  await fill(author, "停止或转人工", "采购人未确认验收口径时暂停承诺");
  await fill(author, "交给下一岗", "附项目编号的样本字段核对表，标注待确认人");
  report.scope_in_new_project_card = await fill(author, "经验范围", "project");
  if (r15) {
    assert.equal(report.scope_in_new_project_card, "project");
    report.sources.selectedFrom = await author.evaluate(() => [...document.querySelectorAll("fieldset label")]
      .filter(el => el.innerText.includes("演练公告") || el.innerText.includes("合成仓储样本核验公告")).map(el => el.innerText));
    assert.deepEqual(report.sources.selectedFrom, ["合成仓储样本核验公告"]);
    assert.equal(await fill(author, "计划存放方式", "memos"), "local");
  } else await fill(author, "计划存放方式", "memos");
  await screenshot(author, "01-create", "候选类型");
  const card = await post(author, "/candidates", "保存为经验候选");
  assert.equal(card.kind, "procedure");
  assert.equal(card.audience, "project");
  assert.equal(card.destination, "memos");
  const review = await post(author, "/review", "发起经验审阅");
  const sales = await open("sales");
  await fill(sales, "需要什么上下文或经验", "样本字段核对表");
  const pending = await post(sales, "/recall", "检索当前有权使用的经验");
  assert.equal(pending.items.length, 0);
  report.pending_hits = pending.items.length;
  await button(sales, "团队已审阅经验");
  await button(sales, "待审阅候选");
  await sales.waitForSelector('section[aria-label="当前范围经验记录"] li button');
  await sales.click('section[aria-label="当前范围经验记录"] li button');
  await sales.waitForFunction(text => document.body.innerText.includes(text), {}, steps);
  report.candidate_detail_source_links = await sales.evaluate(() => [...document.querySelectorAll("main a")].filter(a => a.href.includes("warehouse.example/notice")).length);
  await button(sales, "前往草稿与审阅");
  await sales.waitForFunction(() => document.body.innerText.includes("阅读待审内容"));
  const supervisor = await open("owner", 1440, true);
  const experiencePreview = r15 ? supervisor.waitForResponse(res =>
    new URL(res.url()).pathname === "/api/reviews/" + review.id + "/experience" && res.request().method() === "GET") : null;
  await button(supervisor, "阅读待审内容", "summary");
  if (experiencePreview) {
    const preview = await experiencePreview;
    assert.equal(preview.status(), 200);
    assert.equal((await preview.json()).record.id, card.id);
    delete report.roles.owner.before_decision_memory_reads;
    report.roles.owner.experience_review_status = preview.status();
  }
  await fill(supervisor, "审阅理由", "合成演练，测试仅展开审阅队列时能否接受。");
  await supervisor.waitForFunction(() => [...document.querySelectorAll("button")].some(b => b.innerText === "接受" && !b.disabled));
  report.review = await supervisor.evaluate(steps => {
    const el = [...document.querySelectorAll("article")].find(n => n.querySelector("details[open]"));
    return { contains_steps: el.textContent.includes(steps), empty_sections: [...el.querySelectorAll("dd")].filter(n => n.innerText === "未填写").length,
      linked_source_count: el.querySelectorAll("a").length, can_accept: ![...el.querySelectorAll("button")].find(b => b.innerText === "接受").disabled };
  }, steps);
  if (r15) {
    assert.equal(report.review.contains_steps, true);
    assert.equal(report.review.linked_source_count, 1);
    assert.equal(report.review.empty_sections, 0);
    await button(supervisor, "查看第 1 版原文");
    await supervisor.waitForFunction(() => document.body.innerText.includes("验收口径待书面确认"));
    report.review.exact_source = true;
  }
  await screenshot(supervisor, "02-review", "阅读待审内容");
  const decision = await post(supervisor, "/decision", "接受");
  assert.equal(decision.id, review.id);
  await button(author, "刷新经验与审阅状态");
  const approved = await post(author, "/approve", "依据有效审阅批准本地经验");
  assert.equal(approved.id, card.id);
  assert.equal(approved.reviewer_user_id, fixture.accounts.owner.user_id);
  assert.equal(approved.owner_user_id, fixture.accounts.sa.user_id);
  report.distinct_reviewer = approved.reviewer_user_id !== approved.owner_user_id;
  await author.waitForFunction(() => document.body.innerText.includes("发布这条已批准经验"));
  await author.click('label:has(input[type=checkbox]):not(section[aria-label="查找当前可用经验"] label) input[type=checkbox]');
  report.publish_disabled = await author.evaluate(() => [...document.querySelectorAll("button")].find(b => b.innerText === "发布这条已批准经验")?.disabled);
  const recipient = await open("delivery");
  async function recall(page) {
    await fill(page, "需要什么上下文或经验", "样本字段核对表");
    return post(page, "/recall", "检索当前有权使用的经验");
  }
  const match = await recall(recipient);
  assert.equal(match.items[0]?.id, card.id);
  await recipient.waitForSelector("blockquote", {visible:true});
  report.handoff = await recipient.evaluate(steps => {
    const el = document.querySelector("blockquote");
    return { body_correct: el.innerText.includes(steps), source_links: el.querySelectorAll("a").length,
      actions: el.querySelectorAll("button").length };
  }, steps);
  if (r15) {
    assert.equal(report.handoff.source_links, 1);
    assert.ok(report.handoff.actions > 0);
  }
  report.handoff.ref_count = match.items[0].source_refs.length;
  report.handoff.mode = match.items[0].retrieval_mode;
  await screenshot(recipient, "03-recall", "需要什么上下文或经验");
  await button(recipient, "团队已审阅经验");
  await recipient.click('section[aria-label="当前范围经验记录"] li button');
  await recipient.waitForSelector('a[href*="warehouse.example/notice"]');
  report.handoff.detail_link_after_switch_and_select = true;
  const mobile = await open("service", 390);
  assert.equal((await recall(mobile)).items[0]?.id, card.id);
  await mobile.waitForSelector("blockquote", { visible: true });
  report.roles.service.result_width = await mobile.evaluate(() => document.documentElement.scrollWidth);
  await screenshot(mobile, "04-narrow", "需要什么上下文或经验");
  await fill(author, "撤销经验的理由", "合成项目验收口径变更，暂停复用");
  await post(author, "/revoke", "撤销本地使用资格");
  let otherTab;
  if (r15) {
    // A separate incognito window is not a tab transition in headless Chrome.
    // Capture the still-open result first, then switch tabs within a single context.
    report.open_before_revalidation = await recipient.evaluate(() => Boolean(document.querySelector("blockquote")));
    otherTab = await recipient.browserContext().newPage();
    await otherTab.bringToFront();
    await recipient.waitForFunction(() => document.hidden, {polling: 100});
  }
  const refreshed = r15 ? recipient.waitForResponse(res =>
    new URL(res.url()).pathname.endsWith("/memories") && res.request().method() === "GET" && res.ok()) : null;
  await recipient.bringToFront();
  if (refreshed) await refreshed;
  await delay(1600);
  report.after_revoke = await recipient.evaluate(() => ({
    check_delay_ms: 1600, brought_to_front: !document.hidden,
    previously_loaded_visible: !!document.querySelector("blockquote"),
    detail_link_present: !!document.querySelector('a[href*="warehouse.example/notice"]'),
  }));
  if (r15) {
    assert.equal(report.after_revoke.brought_to_front, true);
    assert.equal(report.after_revoke.previously_loaded_visible, false);
    assert.equal(report.after_revoke.detail_link_present, false);
    report.after_revoke.tab_switch_revalidated = true;
    await otherTab.close();
  }
  assert.equal((await recall(mobile)).items.length, 0);
  await mobile.waitForFunction(() => document.body.innerText.includes("没有返回当前有权使用的经验"));
  report.after_revoke.repeat_search_empty = true;
  await button(recipient, "刷新经验与审阅状态");
  await recipient.waitForFunction(() => !document.querySelector("blockquote"));
  report.after_revoke.manual_refresh_cleared = true;
  report.finished = new Date().toISOString();
  await fs.writeFile(path.join(target, "receipt.json"), JSON.stringify(report, null, 2) + "\n");
}

try {
  await trial();
} catch (error) {
  if (current && !current.isClosed()) console.error(await current.evaluate(() => document.body.innerText.slice(-1450)));
  throw error;
} finally {
  await browser?.close();
  for (const proc of servers) {
    try { process.kill(-proc.pid, "SIGTERM"); } catch (e) { if (e.code !== "ESRCH") throw e; }
  }
  await fs.rm(stage, { recursive: true, force: true, maxRetries: 4 });
}
