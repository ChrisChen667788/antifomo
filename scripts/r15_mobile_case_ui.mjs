// A synthetic transport around the real commercial service panel. No account or system browser access.
import assert from "node:assert/strict";
import http from "node:http";
import path from "node:path";
import os from "node:os";
import { promises as fs } from "node:fs";
import { fileURLToPath } from "node:url";
import { build } from "vite";
import puppeteer from "puppeteer-core";

assert.equal(process.versions.node.split(".")[0], "22");
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const temp = await fs.mkdtemp(path.join(os.tmpdir(), "af-r15-mobile-"));
const fieldTrial = process.env.ANTIFOMO_MOBILE_REPORT_VERSION === "2.165.2";
const destination = process.env.ANTIFOMO_MOBILE_REPORT_DIR ||
  path.join(root, fieldTrial ? "output/r17/field" : "docs/r15/runs/2.153.1");
const row = {
  id: "case",
  opportunity_id: "deal",
  opportunity_title: "隔离商机",
  revision: 2,
  data: {
    title: "合成工单甲",
    state: "open",
    owner_id: "member",
    impact: "合成记录",
    events: [],
    reviews: [],
    expansions: [],
    crm: {},
  },
  baseline: { title: "已签清单甲", revision: 1, item: "条款甲", acceptance: "核对首响" },
  clocks: { remaining_minutes: null, work_minutes: 0, waiting_minutes: 0, reopen_count: 0 },
};
let issued = 0,
  posts = 0,
  lookup = 0,
  key = "",
  denied = false;
const assets = new Map();
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://127.0.0.1").pathname;
  if (process.env.AF_UI_DEBUG) console.log("mock", url);
  res.setHeader("Cache-Control", "no-store");
  const asset = assets.get(url);
  if (asset) {
    res.writeHead(200, { "Content-Type": asset.type });
    res.end(asset.content);
    return;
  }
  const answer = (body, status = 200) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(body));
  };
  if (url.endsWith("/service-cases"))
    return answer({ items: denied ? [] : [row], crm_write_enabled: false });
  if (url.endsWith("/service-cases/case"))
    return denied ? answer({ detail: "denied" }, 403) : answer(row);
  if (url.includes("/event-result/")) {
    lookup++;
    if (fieldTrial && lookup === 1) return answer({ status: "committed", revision: row.revision + 1 });
    return answer(
      url.endsWith("/" + key)
        ? { status: "committed", revision: row.revision }
        : { status: "not_submitted" },
    );
  }
  if (req.method === "POST" && url.endsWith("/events")) {
    posts++;
    const chunks = [];
    for await (const piece of req) chunks.push(piece);
    const event = JSON.parse(Buffer.concat(chunks).toString());
    if (key !== event.idempotency_key) {
      issued++;
      key = event.idempotency_key;
      row.revision++;
      row.data.events.push({
        action: event.action,
        note: event.note,
        state: "open",
        at: "2026-12-12T11:00:00+08:00",
      });
    }
    // Headers have arrived, but the acknowledgement body is interrupted after commit.
    res.writeHead(200, { "Content-Type": "application/json", "Content-Length": "200" });
    res.write("{");
    setTimeout(() => res.destroy(), 35);
    return;
  }
  if (url.startsWith("/api/")) return answer({ items: [], choices: [], cases: [] });
  answer({}, 404);
});
let browser;
try {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = "http://127.0.0.1:" + server.address().port;
  const entry = path.join(root, "r15-mobile-isolated.tsx");
  const source = `
    import {createRoot} from "react-dom/client";
    import "@/app/globals.css";
    import {ProjectServiceCases} from "@/components/commercial/project-service-cases";
    sessionStorage.setItem("antifomo:case-note:trial:member:case",JSON.stringify({note:"此前缓存样本",revision:2}));
    const root=createRoot(document.getElementById("app"));
    window.testAs=(user)=>root.render(<ProjectServiceCases token={"synthetic-"+user} userId={user} persona="service" space={{role:"reviewer",space_id:"trial"}} opportunity={{id:"deal"}} initialCaseId="case" assignees={[{name:"服务成员",user_id:"member",role:"reviewer",persona:"service"}]} onExpired={()=>{}} onForbidden={()=>{}}/>);
    window.testAs("member");
  `;
  const bundle = await build({
    root,
    envFile: false,
    configFile: false,
    logLevel: "error",
    cacheDir: path.join(temp, "cache"),
    define: {
      "process.env.NEXT_PUBLIC_API_BASE_URL": JSON.stringify(base),
      "process.env.NODE_ENV": '"production"',
    },
    resolve: { alias: { "@": path.join(root, "src") } },
    plugins: [
      {
        name: "isolated-commercial-panel",
        resolveId(id) {
          if (id === entry) return entry;
        },
        load(id) {
          if (id === entry) return source;
        },
      },
    ],
    build: {
      write: false,
      publicDir: false,
      outDir: path.join(temp, "build"),
      lib: { entry, formats: ["es"] },
    },
  });
  let style = "",
    script = "";
  for (const asset of (Array.isArray(bundle) ? bundle : [bundle]).flatMap((b) => b.output)) {
    const url = "/" + asset.fileName;
    const css = url.endsWith(".css");
    if (css) style += '<link href="' + url + '" rel="stylesheet">';
    if (asset.isEntry) script += '<script type="module" src="' + url + '"></script>';
    assets.set(url, {
      type: css ? "text/css" : "application/javascript",
      content: css ? asset.source : asset.code,
    });
  }
  assets.set("/", {
    type: "text/html;charset=utf-8",
    content:
      '<!doctype html><html lang="zh-CN"><head><meta name="viewport" content="width=device-width,initial-scale=1">' +
      style +
      '</head><body><main id="app" style="padding:10px"></main>' +
      script +
      "</body></html>",
  });
  browser = await puppeteer.launch({
    headless: true,
    userDataDir: path.join(temp, "profile"),
    executablePath:
      process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    args: ["--disable-background-networking", "--disable-sync", "--no-first-run"],
  });
  const page = await browser.newPage();
  page.setDefaultTimeout(6500);
  page.on("pageerror", (error) => console.error("isolated page", error.message));
  await page.setRequestInterception(true);
  page.on("request", (r) => void (r.url().startsWith(base + "/") ? r.continue() : r.abort()));
  if (fieldTrial) await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: "light" }]);
  const viewport = { width: 390, height: 844, isMobile: true, hasTouch: true, deviceScaleFactor: fieldTrial ? 2 : 1 };
  await page.setViewport(viewport);
  await page.goto(base);
  if (process.env.AF_UI_DEBUG) {
    await new Promise((r) => setTimeout(r, 1200));
    console.log(
      "state",
      script,
      await page.evaluate(() => [
        document.body.innerText.slice(0, 500),
        Array.from(document.querySelectorAll("textarea")).map((e) => [
          e.disabled,
          e.getAttribute("aria-label"),
        ]),
      ]),
    );
  }
  const field = 'textarea[aria-label="处理依据或回访笔记"]:not(:disabled)';
  await page.waitForSelector(field);
  const click = async (text) => {
    await page.waitForFunction(
      (name) =>
        [...document.querySelectorAll("button")].some(
          (b) => !b.disabled && b.textContent.trim() === name,
        ),
      {},
      text,
    );
    await page.evaluate(
      (name) =>
        [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === name).click(),
      text,
    );
  };
  const input = async (text) => {
    await page.waitForSelector(field);
    await page.$eval(
      field,
      (el, v) => {
        el.focus();
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(el, v);
        el.dispatchEvent(new Event("input", { bubbles: true }));
      },
      text,
    );
  };
  assert.equal(await page.$eval(field, (e) => e.value), "");
  await page.select('select[aria-label="处置动作"]', "respond");
  const note = "合成场景：先核实当前交付依据，再约定回访。" + "长笔记".repeat(160);
  await input(note);
  await page.setViewport({ ...viewport, height: 410 });
  const view = await page.evaluate(() => ({
    focus: document.activeElement?.getAttribute("aria-label"),
    overflow: document.documentElement.scrollWidth - innerWidth,
    copies: [sessionStorage, localStorage].filter((s) => /长笔记|此前缓存样本/.test(JSON.stringify(s)))
      .length,
  }));
  assert.equal(view.focus, "处理依据或回访笔记");
  assert.equal(view.overflow, 0);
  assert.equal(view.copies, 0);
  await page.setOfflineMode(true);
  await page.waitForFunction(() => document.body.innerText.includes("工单内容已隐藏"));
  assert.equal(await page.evaluate(() => document.body.textContent.includes("已签清单甲")), false);
  await page.setOfflineMode(false);
  await page.waitForSelector(field);
  assert.equal(await page.$eval(field, (e) => e.value), note);
  assert.equal(issued, 0);
  await click("提交处置记录");
  await click("按原请求核对结果");
  if (fieldTrial) {
    await page.waitForFunction(() => document.body.innerText.includes("原请求仍待核对"));
    assert.equal(await page.evaluate(() => document.body.innerText.includes("提交处置记录")), false);
    assert.equal(posts, 1);
    await page.setViewport(viewport);
    await page.evaluate(() => [...document.querySelectorAll("button")]
      .find(el => el.textContent.trim() === "按原请求核对结果").scrollIntoView({ block: "center" }));
    await fs.mkdir(destination, { recursive: true });
    await page.screenshot({ path: path.join(destination, "receipt.png") });
    await click("按原请求核对结果");
  }
  await page.waitForFunction(() => document.body.innerText.includes("长笔记"));
  assert.equal(lookup, fieldTrial ? 2 : 1);
  assert.equal(issued, 1);
  assert.equal(row.data.events.length, 1);
  assert.equal(row.data.events[0].action, "respond");
  await page.setViewport(viewport);
  await page.reload();
  await page.waitForFunction(() => document.body.innerText.includes("长笔记"));
  assert.equal(posts, 1);
  await input("临时证据甲");
  const start = Date.now();
  denied = true;
  await page.waitForFunction(
    () =>
      !document.body.textContent.includes("已签清单甲") &&
      !document.body.textContent.includes("长笔记") &&
      ![...document.querySelectorAll("textarea")].some((e) => e.value.includes("临时证据甲")),
    { timeout: 30000 },
  );
  const masked = Date.now() - start;
  assert.ok(masked < 30000);
  await page.evaluate(() => window.testAs("different"));
  await page.waitForFunction(() => !document.body.textContent.includes("合成工单甲"));
  assert.equal(issued, 1);
  const result = {
    version: fieldTrial ? "2.165.2" : "2.153.1",
    ...(fieldTrial ? { mismatched_revision_blocked: 1 } : {}),
    fixture: "isolated component and synthetic HTTP",
    browser: await browser.version(),
    width: 390,
    height: [844, 410],
    ...view,
    revocation_to_mask_ms: masked,
    post_requests: posts,
    writes: issued,
    checks: lookup,
    first_responses: row.data.events.length,
    interrupted_cases: 1,
    recovered: 1,
    unresolved: 0,
    lost_notes: 0,
    reentry_minutes: 0,
    real_device: false,
  };
  await fs.mkdir(destination, { recursive: true });
  await fs.writeFile(path.join(destination, "mobile.json"), JSON.stringify(result, null, 2) + "\n");
  console.log(result);
} finally {
  await browser?.close();
  server.closeAllConnections();
  await new Promise((resolve) => server.close(resolve));
  await fs.rm(temp, { recursive: true, force: true });
}
