// Run from the project checkout: node scripts/r5_delivery_browser.mjs [receipt.json]
// Requires installed npm dependencies, backend/.venv311, Chrome, soffice and pdftotext.
import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";
import { execFile, spawn } from "node:child_process";
import fs from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import puppeteer from "puppeteer-core";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const python = process.env.R5_PYTHON || path.join(root, "backend/.venv311/bin/python");
const receipt = path.resolve(process.argv[2] ?? path.join(os.tmpdir(), "r5-four-docs-browser.json"));
const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "af-doc-browser-"));
const downloads = path.join(tmp, "downloads");
const webDir = path.join(tmp, "web");
const run = promisify(execFile);
const profiles = [
  ["solution", "方案说明", "技术路线与取舍", "算力"],
  ["poc", "POC 验证报告", "验证设计与指标实测", "未实测"],
  ["acceptance", "验收报告", "验收测试与签认", "客户签认待确认"],
  ["operations", "运维移交手册", "运维范围与负责人", "责任人"],
];
const env = {
  ...process.env, COMMERCIAL_TEAM_MODE: "true", WECHAT_AGENT_AUTO_START: "false",
  PENDING_ITEM_RECOVERY_ENABLED: "false", RESEARCH_JOB_WORKER_ENABLED: "false",
  DATABASE_URL: "sqlite:///" + path.join(tmp, "delivery.sqlite"),
  LLM_PROVIDER: "mock", STRATEGY_LLM_PROVIDER: "mock", COMMERCIAL_MEMORY_CONFIG_PATH: "",
  LANGCHAIN_TRACING_V2: "false", LANGSMITH_TRACING: "false", NEXT_TELEMETRY_DISABLED: "1",
};
const children = [];
let browser;

async function freePort() {
  const socket = net.createServer();
  await new Promise((resolve, reject) => socket.once("error", reject).listen(0, "127.0.0.1", resolve));
  const port = socket.address().port;
  await new Promise((resolve) => socket.close(resolve));
  return port;
}
function start(command, args, cwd) {
  const child = spawn(command, args, { cwd, env, stdio: ["ignore", "pipe", "pipe"], detached: true });
  children.push(child);
  let log = "";
  for (const stream of [child.stdout, child.stderr]) stream.on("data", (chunk) => { log = (log + chunk).slice(-2400); });
  child.on("error", (err) => { log += err.message; });
  return { child, log: () => log };
}
async function waitServer(url, proc) {
  const end = Date.now() + 120000;
  while (Date.now() < end) {
    if (proc.child.exitCode !== null || proc.child.signalCode) break;
    try { if ((await fetch(url, { signal: AbortSignal.timeout(2500) })).ok) return; } catch {}
    await delay(250);
  }
  throw new Error("Local test server did not become ready: " + proc.log());
}
async function downloaded(filename) {
  for (let i = 0; i < 150; i++) {
    try { return await fs.readFile(filename); } catch (error) { if (error.code !== "ENOENT") throw error; }
    await delay(100);
  }
  throw new Error("Browser did not save the selected document");
}
const wordText = [
  "import sys, zipfile, xml.etree.ElementTree as E",
  "with zipfile.ZipFile(sys.argv[1]) as f: doc = E.fromstring(f.read('word/document.xml'))",
  "print(' '.join(t.text or '' for t in doc.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')))",
].join("\n");
async function checkWorkspace() {
  await fs.mkdir(downloads);
  await fs.mkdir(webDir);
  // Next writes config and types at startup. Run a snapshot of the source so concurrent
  // QA and the user's own dev server can continue using the original checkout.
  for (const name of ["src", "public", "package.json", "package-lock.json", "tsconfig.json", "next.config.ts", "postcss.config.mjs"]) {
    await fs.cp(path.join(root, name), path.join(webDir, name), { recursive: true });
  }
  await fs.symlink(path.join(root, "node_modules"), path.join(webDir, "node_modules"), "dir");
  const apiPort = await freePort();
  let webPort = await freePort();
  while (webPort === apiPort) webPort = await freePort();
  const api = "http://127.0.0.1:" + apiPort, web = "http://127.0.0.1:" + webPort;
  env.NEXT_PUBLIC_API_BASE_URL = api;
  env.COMMERCIAL_CORS_ORIGINS = web;
  const candidateJourneys = process.argv.includes("--r7-journeys-redesign");
  const r12 = process.argv.includes("--r12");
  const r11 = r12 || process.argv.includes("--r11");
  const workTracks = r11 || process.argv.includes("--track-releases");
  const workspaceViews = process.argv.includes("--workspace-views");
  const visualAssets = process.argv.includes("--visual-assets");
  const r8 = process.argv.includes("--r8");
  const r9 = process.argv.includes("--r9");
  const stableR8 = (workTracks && process.env.R10_BROWSER_LAYOUT === "stable") || (r8 && process.env.R8_BROWSER_LAYOUT === "stable") || (r9 && process.env.R9_BROWSER_LAYOUT === "stable");
  if (r8 || r9) env.ANTIFOMO_R8_FIXTURE = "1";
  if (stableR8) {
    delete env.NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES;
    delete env.NEXT_PUBLIC_COMMERCIAL_PILOT_SPACES;
    delete env.NEXT_PUBLIC_COMMERCIAL_LAYOUT;
  } else if (workTracks || workspaceViews || visualAssets || r8 || r9 || candidateJourneys || process.argv.includes("--r7-redesign")) {
    env.NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES = "*";
  }
  const production=process.env.R7_BROWSER_BUILD==="production";
  const nextCli=path.join(root,"node_modules/next/dist/bin/next");
  if(production) await run(process.execPath,[nextCli,"build","--webpack"],{cwd:webDir,env,timeout:240000,maxBuffer:8*1024*1024});
  const webServer = start(process.execPath, [nextCli, ...(production?["start"]:["dev","--webpack"]), "-H", "127.0.0.1", "-p", String(webPort)], webDir);
  const radarOnly = process.argv.includes("--r6-radar");
  if (radarOnly || process.argv.includes("--early")) {
    const fixtureDir = path.join(tmp, "early");
    env.DATABASE_URL = "sqlite:///" + path.join(fixtureDir, "team.sqlite");
    await Promise.all([
      waitServer(web + "/commercial", webServer),
      run(python, [path.join(root,"scripts/r5_provision_team_browser.py"), "--directory", fixtureDir], {cwd:root, env}),
    ]);
    const backend = start(python, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(apiPort)], path.join(root, "backend"));
    await waitServer(api + "/healthz", backend);
    if (radarOnly) {
      await run(process.execPath, [path.join(root, "scripts/r6_radar_browser.mjs"),
        path.join(fixtureDir, "synthetic-access.json"), web, api, receipt], {cwd:root, env, timeout:300000});
      console.log("Verified the signed-in radar workbench. Receipt:", receipt);
      return;
    }
    await run(process.execPath,[path.join(root, "scripts/r5_team_browser.mjs")], {cwd:root, timeout:300000,
      env:{...env, COMMERCIAL_E2E_SEED:path.join(fixtureDir,"synthetic-access.json"),
        COMMERCIAL_E2E_API:api, COMMERCIAL_E2E_WEB:web, R5_BROWSER_RECEIPT:receipt}});
    console.log("Verified the seven-stage sales workbench. Receipt:", receipt);
    return;
  }
  const seedCode = [
    "from pathlib import Path",
    "import sys",
    "sys.path.insert(0, 'scripts')",
    "from r5_delivery_replay import run",
    "folder = Path(sys.argv[1])",
    "run(folder, browser_fixture=folder / 'access.json')",
    ...(workspaceViews || workTracks ? ["from r10_workspace_views_fixture import create_team", "create_team(folder)"] : []),
  ].join("\n");
  const webReady = waitServer(web + "/commercial", webServer);
  await Promise.all([webReady, run(python, ["-c", seedCode, tmp], { cwd: root, env, timeout: 180000 })]);
  let migrationRevision;
  if (workTracks) {
    const migrationOptions = { cwd: path.join(root, "backend"), env, timeout: 120000 };
    await run(python, ["-m", "alembic", "upgrade", "head"], migrationOptions);
    const current = await run(python, ["-m", "alembic", "current"], migrationOptions);
    migrationRevision = current.stdout.trim().split(/\s+/)[0];
    assert.match(migrationRevision, /^\d{8}_\d{4}$/);
  }
  const fixture = JSON.parse(await fs.readFile(path.join(tmp, "access.json"), "utf8"));
  assert.equal(fixture.synthetic, true);
  const backendArgs = workTracks ? [path.join(root, "scripts/r10_browser_origin.py"), tmp, String(apiPort)] : ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(apiPort)];
  if (workTracks) env.PYTHONPATH = path.join(root, "backend");
  const backend = start(python, backendArgs, path.join(root, "backend"));
  await waitServer(api + "/healthz", backend);
  browser = await puppeteer.launch({
    headless: true, userDataDir: path.join(tmp, "chrome-profile"),
    executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  });
  const page = await browser.newPage();
  page.setDefaultTimeout(45000);
  await page.setViewport({ width: 1440, height: 1000 });
  const cdp = await page.createCDPSession();
  await cdp.send("Page.setDownloadBehavior", { behavior: "allow", downloadPath: downloads });
  const pageErrors = [];
  const interactions = {};
  let phase = "2.18";
  const clock = new Map([[phase, performance.now()]]);
  function enterPhase(name) {
    const row = interactions[phase];
    if (row) row.elapsed_seconds = Math.round((performance.now() - clock.get(phase))/100)/10;
    phase = name;
    clock.set(name,performance.now());
  }
  await page.exposeFunction("recordWorkbenchClick",() => {
    const row = interactions[phase] ??= {clicks:0, elapsed_seconds:0};
    row.clicks += 1;
  });
  await page.evaluateOnNewDocument(() => document.addEventListener("click", () => {
    void window.recordWorkbenchClick();
  }, true));
  page.on("pageerror", (err) => pageErrors.push(err.message));
  page.on("console",message=>{
    if(message.type()!=="error") return;
    const text=message.text();
    if(/Encountered two children|Each child in a list|hydration failed|Rendered (more|fewer) hooks/i.test(text)) pageErrors.push(text);
    if(process.env.R5_BROWSER_TRACE==="1") console.log("Browser",text.slice(0,350));
  });
  if (process.env.R5_BROWSER_TRACE === "1") page.on("response", res => {
    if (res.url().startsWith(api) && (res.request().method() !== "GET" || res.status() >= 400)) {
      console.log(res.request().method(),new URL(res.url()).pathname,res.status());
    }
  });
  await page.setRequestInterception(true);
  page.on("request", (req) => {
    const url = new URL(req.url());
    const allowed = [web, api].includes(url.origin) || ["blob:", "data:", "about:"].includes(url.protocol);
    void (allowed ? req.continue() : req.abort());
  });
  async function click(text, partial = false) {
    if(process.env.R5_BROWSER_TRACE==="1") console.log("Activate",text);
    const match = (wanted, part) => Array.from(document.querySelectorAll("button"))
      .find((b) => !b.disabled && (!b.closest("details:not([open])") || b.closest("summary")) && b.checkVisibility() && b.getClientRects().length &&
        (part ? b.textContent.includes(wanted) : b.textContent.trim() === wanted));
    const target = await page.waitForFunction(match, {}, text, partial);
    await target.asElement().click();
    await target.dispose();
  }
  await page.goto(web + "/commercial", { waitUntil: "networkidle2" });
  if (process.argv.includes("--r13-visit")) {
    const { verifyFirstVisit } = await import("./r13_first_visit_browser.mjs");
    const report = await verifyFirstVisit({page, fixture, web, click});
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({...report, page_errors:0}, null, 2) + "\n");
    return;
  }
  if (workTracks) {
    const { verifyTracks } = await import("./r10_release_browser.mjs");
    const report = await verifyTracks({ page, web, api, fixture, receipt, click, production, stable: stableR8 });
    if (r11) {
      const { verifyCommercialR11 } = await import("./r11_workbench_browser.mjs");
      report.r11 = await verifyCommercialR11({page, web, api, fixture, receipt, stable:stableR8});
    }
    if (r12) {
      const { verifyR12 } = await import("./r12_workbench_browser.mjs");
      report.r12 = await verifyR12({page, web, api, fixture, receipt, stable:stableR8});
    }
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({...report, migration_revision: migrationRevision, page_errors: 0}, null, 2) + "\n");
    return;
  }
  if (workspaceViews) {
    const { verifyWorkspaceViews } = await import("./r10_workspace_views_browser.mjs");
    const report = await verifyWorkspaceViews({page, web, api, fixture, receipt, click, production});
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({...report, page_errors: 0}, null, 2) + "\n");
    console.log("Verified workspace views:", receipt);
    return;
  }
  if (visualAssets) {
    const { verifyCommercialVisualAssets } = await import("./r8_visual_assets_browser.mjs");
    const report = await verifyCommercialVisualAssets({page, web, api, fixture, receipt, production});
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({...report, page_errors: 0}, null, 2) + "\n");
    console.log("Verified commercial visual assets:", receipt);
    return;
  }
  if (r9) {
    const { verifyR9 } = await import("./r9_workspace_browser.mjs");
    const report = await verifyR9({page, fixture, web, api, click, downloads, downloaded, production, stableR8});
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({...report, page_errors: 0}, null, 2) + "\n");
    console.log("Verified R9 business milestones:", receipt);
    return;
  }
  if (r8) {
    const { verifyR8 } = await import("./r8_workspace_browser.mjs");
    const report = await verifyR8({page, fixture, web, api, click, downloads, downloaded, production, stableR8});
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({...report, page_errors: 0}, null, 2) + "\n");
    console.log("Verified R8 business milestones:", receipt);
    return;
  }
  const uxMode = ["--r7-ux","--r7-roles","--r7-access","--r7-redesign"].find(flag=>process.argv.includes(flag));
  if (uxMode) {
    const verify = uxMode==="--r7-redesign" ? (await import("./r7_redesign_browser.mjs")).verifyRedesign
      : uxMode==="--r7-roles" ? (await import("./r7_roles_browser.mjs")).verifyRoleJourneys
      : uxMode==="--r7-access" ? (await import("./r7_access_browser.mjs")).verifyAccess
      : (await import("./r7_ux_browser.mjs")).verifyUx;
    const result=await verify({page,fixture,web,api,click,downloads,downloaded});
    assert.deepEqual(pageErrors,[]);
    await fs.writeFile(receipt,JSON.stringify({...result,page_errors:0},null,2)+"\n");
    console.log("Verified commercial workbench",uxMode,receipt);
    return;
  }
  if (candidateJourneys || process.argv.includes("--r7")) {
    const { verifyR7Workspace } = await import("./r7_workspace_browser.mjs");
    const checks = await verifyR7Workspace({ page, fixture, api, click, downloads, downloaded, candidate: candidateJourneys });
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt, JSON.stringify({ environment: "isolated", ...(candidateJourneys ? {workbench: "2.36.2", build: production ? "production" : "development"} : {}), checks, page_errors: pageErrors.length }, null, 2) + "\n");
    console.log("Verified authenticated R7 journeys:", receipt);
    return;
  }
  if (process.argv.includes("--r6-field")) {
    const {verifyR6Workbench} = await import("./r6_field_browser_steps.mjs");
    const outcome = await verifyR6Workbench({page,fixture,web,api,receipt});
    assert.deepEqual(pageErrors, []);
    await fs.writeFile(receipt,JSON.stringify({...outcome,page_errors:pageErrors.length},null,2)+"\n");
    console.log("Verified 2.24–2.26 authenticated browser journeys:", receipt);
    return;
  }
  await signInFromForm(page, fixture.username, fixture.password);
  await click("客户与商机");
  await click(fixture.opportunity_title, true);
  await click("交付与服务移交");
  await click("服务移交");
  async function labelledSelect(name) {
    const handle = await page.waitForFunction((text) => Array.from(document.querySelectorAll("article label"))
      .find((label) => label.firstChild?.textContent.trim() === text)?.querySelector("select"), {}, name);
    return handle.asElement();
  }
  const select = await labelledSelect("导出文档");
  const revisions = await labelledSelect("导出移交包版本");
  const options = await select.evaluate((el) => Array.from(el.options, (o) => [o.value, o.text]));
  assert.deepEqual(options, [["full", "完整移交包"], ...profiles.map(([kind, label]) => [kind, label])]);
  const results = [], digests = new Set(), snapshots = new Set();
  async function checkDownload({kind, label, format, button, ext, revision, markers}) {
    const expected = "/api/commercial/opportunities/" + fixture.opportunity_id + "/service-packs/" + fixture.pack_id + "/export";
    const waiting = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.origin === api && url.pathname === expected && response.request().method() === "GET";
    });
    const target = await select.evaluateHandle((el, name) => Array.from(el.closest("article").querySelectorAll("button")).find((b) => b.textContent.trim() === name), button);
    assert(target.asElement(), "Missing export control");
    await target.asElement().click();
    await target.dispose();
    const response = await waiting;
    const params = new URL(response.url()).searchParams;
    assert.equal(params.get("document"), kind);
    assert.equal(params.get("format"), format);
    assert.equal(params.get("revision"), String(revision));
    assert.equal(response.status(), 200);
    const headers = response.headers();
    const digest = headers["x-content-digest"], snapshot = headers["x-snapshot-digest"];
    assert.match(digest, /^[a-f0-9]{64}$/);
    assert.match(snapshot, /^[a-f0-9]{64}$/);
    assert.notEqual(snapshot, digest);
    const file = path.join(downloads, label + "-" + fixture.pack_id + "-r" + revision + "." + ext);
    const bytes = await downloaded(file);
    assert(bytes.length > 0);
    const body = format === "docx" ? (await run(python, ["-c", wordText, file])).stdout : bytes.toString("utf8");
    for (const text of [label, ...markers, "冻结来源", "附件清单", digest, snapshot]) {
      assert(body.includes(text), kind + " " + format + " missing required document content: " + text);
    }
    return { digest, snapshot, result: { format, bytes: bytes.length, http: response.status(), contents_verified: true } };
  }
  for (const [kind, label, heading, marker] of profiles) {
    await select.select(kind);
    const formats = [], kindDigests = new Set();
    for (const [format, button, ext] of [["markdown", "导出 Markdown", "md"], ["docx", "导出 Word", "docx"]]) {
      const { digest, snapshot, result } = await checkDownload({
        kind, label, format, button, ext, revision: fixture.revision, markers: [heading, marker, "已认领"],
      });
      kindDigests.add(digest); digests.add(digest); snapshots.add(snapshot);
      formats.push(result);
    }
    assert.equal(kindDigests.size, 1);
    results.push({ document: kind, label, section: heading, formats });
  }
  assert.equal(digests.size, 4); assert.equal(snapshots.size, 1);
  await revisions.select("1");
  const historical = await checkDownload({kind: "operations", label: "运维移交手册",
    format: "markdown", ext: "md", button: "导出 Markdown", revision: 1, markers: ["运维范围与负责人", "待认领"]});
  assert(!digests.has(historical.digest));
  assert(!snapshots.has(historical.snapshot));
  assert.equal((await fs.readdir(downloads)).length, 9);
  async function signIn(username) {
    await page.goto(web + "/commercial");
    await signInFromForm(page, username, fixture.password);
    await page.waitForSelector('nav[aria-label="商业工作台功能"]');
  }
  async function openProject() {
    await click("客户与商机");
    await click(fixture.opportunity_title, true);
    await click("交付与服务移交");
    await click("架构与 POC");
  }
  async function expandPoc() {
    const handle = await page.waitForFunction((title) => [...document.querySelectorAll("summary")]
      .find(el => el.textContent.includes(title)), {}, fixture.local_poc.title);
    if (!(await handle.evaluate(el => el.parentElement.open))) await handle.asElement().click();
    await handle.dispose();
  }
  await click("架构与 POC");
  await expandPoc();
  await page.evaluate((title) => {
    const plan = [...document.querySelectorAll("summary")].find(el => el.textContent.includes(title)).parentElement;
    [...plan.querySelectorAll("summary")].find(el => el.textContent.includes("补录实测结果")).click();
  }, fixture.local_poc.title);
  const form = await page.waitForFunction(() => [...document.forms]
    .find(f => f.innerText.includes("本次实测值") && f.getClientRects().length && f.offsetHeight));
  const inputs = await form.asElement().$$("select,input");
  await inputs[0].select("0");
  await inputs[1].type(String(fixture.local_poc.p95_ms));
  const sourceOption = await inputs[2].evaluate((el,id) => [...el.options].find(o => o.value.endsWith(":"+id))?.value,fixture.local_poc.span_id);
  assert(sourceOption, "The measured source must be available to its authorized tester");
  await inputs[2].select(sourceOption);
  const measurement = page.waitForResponse(res => res.url().endsWith("/"+fixture.local_poc.id+"/measurements"));
  await click("保存实测并提交复核");
  assert.equal((await measurement).status(),200);
  await signIn("seller");
  await openProject();
  await expandPoc();
  await page.waitForFunction(value => document.body.innerText.includes("实测 "+value+" ms"), {}, String(fixture.local_poc.p95_ms));
  const review = await page.waitForFunction(() => [...document.forms].find(f => f.innerText.includes("独立复核依据") && !!f.offsetHeight));
  const reason = await review.asElement().$("input");
  await reason.type("核对本机20次认证读取、P95、原始证据及指标单位。");
  const reviewed = page.waitForResponse(res => res.url().endsWith("/"+fixture.local_poc.id+"/review"));
  await click("审阅验证方案");
  assert.equal((await reviewed).status(),200);
  await page.waitForFunction(title => [...document.querySelectorAll("summary")].some(el =>
    el.textContent.includes(title) && el.textContent.includes("已复核")), {}, fixture.local_poc.title);
  const mobileViews = {};
  async function capture(name) {
    const folder = process.env.R5_WORKBENCH_SCREENSHOTS;
    const desktop = page.viewport();
    mobileViews[name] = {};
    if (folder) await fs.mkdir(folder, { recursive: true });
    await page.evaluate(async () => {
      await document.fonts.ready;
      window.scrollTo(0, 0);
      document.querySelector("main")?.scrollTo(0, 0);
    });
    await page.mouse.move(1, 1);
    for (const scheme of ["light", "dark"]) {
      await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: scheme }]);
      await page.waitForFunction(wanted => document.documentElement.dataset.afTheme === wanted, {}, scheme);
      await page.evaluate(async () => {
        const transitions = document.getAnimations().filter(a => Number(a.effect?.getComputedTiming().endTime) <= 800);
        await Promise.allSettled(transitions.map(a => a.finished));
      });
      if (folder) await page.screenshot({ path: path.join(folder, name + (scheme === "dark" ? "-dark" : "") + ".png") });
      await page.setViewport({ ...desktop, width: 390, height: 844 });
      const width = await page.evaluate(() => document.documentElement.scrollWidth);
      assert(width <= 391, name + " overflows on mobile in " + scheme + " mode: " + width);
      mobileViews[name][scheme] = width;
      await page.setViewport(desktop);
    }
    await page.emulateMediaFeatures([]);
  }
  let lifecycle;
  if (process.argv.includes("--lifecycle")) {
    const {runServiceJourney} = await import("./r5_service_browser_steps.mjs");
    const {runQualityBrowserSteps} = await import("./r5_quality_browser_steps.mjs");
    const {runPilotJourney} = await import("./r5_pilot_browser_steps.mjs");
    await signIn("delivery");
    await openProject();
    enterPhase("2.19");
    console.log("2.19 service journey");
    const service = await runServiceJourney({page,fixture,web,api,capture});
    await signIn("seller");
    enterPhase("2.20");
    console.log("2.20 quality journey");
    const quality = await runQualityBrowserSteps(page,{opportunityTitle:fixture.opportunity_title});
    await capture("quality-and-costs");
    enterPhase("2.21");
    console.log("2.21 pilot journey");
    const pilot = await runPilotJourney({page,fixture,web,api,capture});
    lifecycle = {service,quality,pilot};
    if (process.env.R5_OFFICIAL_MANIFEST) {
      const {runOfficialReview} = await import("./r5_official_quality_browser_steps.mjs");
      lifecycle.official_review = await runOfficialReview({page, fixture, api, python, root,
        manifest: process.env.R5_OFFICIAL_MANIFEST});
    }
  }
  enterPhase("finished");
  assert.deepEqual(pageErrors, []);
  const report = { interactions, mobile_390px_widths: mobileViews, interaction_scope:"Automated browser clicks and elapsed time include navigation and account changes; no human time measured", milestone: lifecycle ? "2.18–2.21" : "2.18", lifecycle,
    local_poc: {p95_ms:fixture.local_poc.p95_ms, authenticated_reads:20, independently_reviewed_after_relogin:true}, status: "passed", headless_browser: true,
    fixture: "new local synthetic database", entry: ["商业工作台登录", "客户与商机", "交付与服务移交", "服务移交"],
    downloads_verified: 9, current_revision_downloads: 8, current_document_digests: digests.size,
    current_frozen_snapshots: snapshots.size, historical_revision: { document: "operations",
      format: "markdown", checks: ["prior issue status", "distinct document and snapshot hashes"] },
    page_errors: pageErrors.length, customer_signoffs: 0, documents: results };
  await fs.writeFile(receipt, JSON.stringify(report, null, 2) + "\n", { mode: 0o600 });
  console.log("Verified", report.milestone, "from the authenticated commercial workspace. Receipt:", receipt);
}
try { await checkWorkspace(); } finally {
  try { if (browser) await browser.close(); }
  finally {
    for (const child of children) {
      try { process.kill(-child.pid, "SIGTERM"); } catch (err) { if (err.code !== "ESRCH") throw err; }
    }
    await Promise.all(children.map((child) => child.exitCode !== null || child.signalCode ? undefined :
      new Promise((resolve) => child.once("exit", resolve))));
    await fs.rm(tmp, { recursive: true, force: true, maxRetries: 5 });
  }
}
