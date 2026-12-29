// Disposable R26 seed + real authenticated browser pages. Never sends an external request.
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import { spawn, execFileSync } from "node:child_process";
import { createServer } from "node:net";
import { once } from "node:events";
import {
  mkdirSync,
  mkdtempSync,
  cpSync,
  symlinkSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as wait } from "node:timers/promises";

const repo = fileURLToPath(new URL("../..", import.meta.url));
const slides = process.argv.includes("--slides");
const localTrial = slides && process.argv.includes("--local-ollama");
if (localTrial && !(process.env.COMMERCIAL_LOCAL_MODEL && process.env.COMMERCIAL_LOCAL_DIGEST))
  throw Error("Set the local model and digest for the optional Ollama trial");
const out = join(repo, slides ? "output/slide-studio/browser" : "output/rollout-100/browser");
process.umask(0o077);
mkdirSync(out, { recursive: true });
const ip = "127.0.0.1",
  origin = (port) => "http://" + ip + ":" + port;
const seed = "af-wave-";
async function reserve() {
  const server = createServer();
  server.listen(0, ip);
  await once(server, "listening");
  return server;
}
async function start() {
  const tmp = mkdtempSync(join(out, seed));
  const webapp = join(tmp, "app"),
    python = join(repo, "backend/.venv311/bin/python");
  const stop = [];
  try {
    const a = await reserve(),
      b = await reserve();
    const web = a.address().port,
      api = b.address().port;
    a.close();
    b.close();
    const env = Object.fromEntries(
      [
        "HOME",
        "PATH",
        "LANG",
        "TMPDIR",
        "R26_PLAYWRIGHT",
        "PLAYWRIGHT_BROWSERS_PATH",
        "NODE_PATH",
      ]
        .filter((k) => process.env[k])
        .map((k) => [k, process.env[k]]),
    );
    Object.assign(env, {
      R26_TMP: tmp,
      R26_PORTS: "webport=" + web + "\napiport=" + api,
      COMMERCIAL_CORS_ORIGINS: origin(web),
      NEXT_PUBLIC_API_BASE_URL: origin(api),
      PYTHONDONTWRITEBYTECODE: "1",
      COMMERCIAL_TEAM_MODE: "true",
      COMMERCIAL_REFERENCE_REHEARSAL: "false",
      COMMERCIAL_LOCAL_MODEL: localTrial ? process.env.COMMERCIAL_LOCAL_MODEL : "",
      COMMERCIAL_LOCAL_DIGEST: localTrial ? process.env.COMMERCIAL_LOCAL_DIGEST : "",
      COMMERCIAL_MEMORY_CONFIG_PATH: "",
      WECHAT_AGENT_AUTO_START: "false",
      WECHAT_URL_SEARCH_ENABLED: "false",
      PENDING_ITEM_RECOVERY_ENABLED: "false",
      RESEARCH_JOB_WORKER_ENABLED: "false",
      LANGCHAIN_TRACING_V2: "false",
      LANGSMITH_TRACING: "false",
      LLM_PROVIDER: "mock",
      STRATEGY_LLM_PROVIDER: "mock",
      NEXT_TELEMETRY_DISABLED: "1",
      NEXT_PUBLIC_COMMERCIAL_REDESIGN_SPACES: "*",
    });
    const run = async (cwd, cmd, args) => {
      const child = spawn(cmd, args, { cwd, env, stdio: "ignore" });
      const [code] = await once(child, "exit");
      assert.equal(code, 0, "Failed local step: " + args[1]);
    };
    async function serve(cwd, cmd, args, url) {
      const child = spawn(cmd, args, { cwd, env, stdio: "ignore" });
      stop.push(child);
      for (let i = 0; i < 300 && child.exitCode === null; i++) {
        try {
          if (
            (
              await fetch(url, {
                redirect: "error",
                signal: AbortSignal.timeout(3000),
              })
            ).ok
          )
            return;
        } catch {}
        await wait(250);
      }
      throw Error("Local server did not come up");
    }
    console.log("Preparing isolated commercial fixture");
    await run(repo, python, [
      "-B",
      join(repo, "scripts/r26/seed.py"),
      join(tmp, "store"),
    ]);
    env.DATABASE_URL = "sqlite:///" + join(tmp, "store/r5.sqlite");
    mkdirSync(webapp);
    for (const item of [
      "src",
      "public",
      "package.json",
      "package-lock.json",
      "tsconfig.json",
      "next.config.ts",
      "postcss.config.mjs",
    ])
      cpSync(join(repo, item), join(webapp, item), { recursive: true });
    symlinkSync(
      join(repo, "node_modules"),
      join(webapp, "node_modules"),
      "dir",
    );
    const next = join(webapp, "node_modules/.bin/next");
    console.log("Building private Next.js copy");
    await run(webapp, next, ["build", "--webpack"]);
    await serve(
      join(repo, "backend"),
      python,
      [
        "-B",
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        ip,
        "--port",
        String(api),
        "--no-access-log",
      ],
      origin(api) + "/healthz",
    );
    await serve(
      webapp,
      next,
      ["start", "--hostname", ip, "-p", String(web)],
      origin(web) + "/commercial",
    );
    Object.assign(process.env, { R26_TMP: tmp, R26_PORTS: env.R26_PORTS });
    if (slides) {
      const { exerciseSlides } = await import("./slides_smoke.mjs");
      await exerciseSlides(out, localTrial);
    } else await runChecks();
  } finally {
    for (const child of stop.reverse()) {
      if (child.exitCode === null) {
        child.kill("SIGTERM");
        await Promise.race([
          once(child, "exit"),
          wait(4000, null, { ref: false }),
        ]);
        if (child.exitCode === null) child.kill("SIGKILL");
      }
    }
    rmSync(tmp, { recursive: true, force: true });
  }
}

// The fixture contains local synthetic credentials. Never persist them in captures or logs.
async function partnerSeed(api, fixture) {
  const identities = {};
  async function request(path, body, role = "admin") {
    const response = await fetch(api + path, {
      method: body ? "POST" : "GET",
      headers: {
        "Content-Type": "application/json",
        ...(identities[role]?.token
          ? { Authorization: "Bearer " + identities[role].token }
          : {}),
      },
      redirect: "error",
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok)
      throw Error(
        "Local setup " +
          (body?.change?.kind ?? body?.action ?? "read") +
          " failed with HTTP " +
          response.status,
      );
    return response.json();
  }
  for (const name of ["admin", "editor", "legal"]) {
    const { access_token } = await request(
      "/api/commercial/auth/login",
      fixture[name],
      name,
    );
    identities[name] = { token: access_token };
    identities[name].id = (await request("/api/me", undefined, name)).user_id;
  }
  const inHours = (n) => new Date(Date.now() + 3600000 * n).toISOString();
  const volumesUrl =
    "/api/commercial/opportunities/" +
    fixture.projects.bid +
    "/bidroom/volumes";
  let volumes = await request(volumesUrl);
  const lot = "02 包 · 内网培训";
  // R26 appends an intentionally blank final page to each file. Combine only the two
  // populated fixture pages so the block on incomplete source material stays intact.
  const pdf = execFileSync(join(repo, "backend/.venv311/bin/python"), [
    "-B",
    "-c",
    [
      "import sys, io",
      "from pypdf import PdfWriter, PdfReader",
      "writer = PdfWriter()",
      "for source in sys.argv[1:]:",
      "    writer.add_page(PdfReader(source).pages[0])",
      "sink=io.BytesIO()",
      "writer.write(sink)",
      "sys.stdout.buffer.write(sink.getvalue())",
    ].join("\n"),
    ...["补充附件.pdf", "原厂授权.pdf"].map((name) =>
      join(process.env.R26_TMP, "long", name),
    ),
  ]);
  const digest = createHash("sha256").update(pdf).digest("hex");
  const register = (action, data) =>
    request(volumesUrl, {
      action,
      basis: volumes.basis,
      idempotency_key: randomUUID(),
      expected_revision: volumes.revision,
      ...data,
    });
  assert.equal(
    volumes.volumes.length,
    0,
    "Expected an empty synthetic source ledger",
  );
  {
    volumes = await register("register", {
      lot,
      title: "验收培训与原始记录（合成）",
      total: 2,
      parts: [{ name: "training.pdf", digest, start: 1, end: 2 }],
      bidder: "Direct",
      issuer: "OEM",
      product: "Service",
      delegated: true,
      deadline: inHours(72),
      opening: inHours(96),
      performance: inHours(144),
    });
    const volume = volumes.volumes.find((v) => v.lot === lot).id;
    volumes = await register("parse", {
      volume,
      part: 1,
      digest,
      content: pdf.toString("base64"),
    });
    volumes = await register("assign", {
      volume,
      start: 1,
      end: 2,
      owner: identities.editor.id,
    });
  }
  const url = "/api/commercial/spaces/" + fixture.space + "/organizations";
  const project = fixture.projects.deal;
  let view = await request(url);
  assert.equal(
    view.organizations.length,
    0,
    "Expected a fresh local directory",
  );
  const organization = randomUUID();
  const change = async (kind, data, role = "admin") => {
    const response = await request(
      url,
      {
        organization,
        expected_revision: view.revision,
        authority_revision: view.authority_revision ?? 0,
        idempotency_key: randomUUID(),
        change: { kind, ...data },
      },
      role,
    );
    view =
      role === "admin"
        ? response
        : await request(url + "?organization=" + organization);
  };
  await change("init", { name: "松屿科技（合成）" });
  const owner = view.membership;
  await change("directory", {
    watermark: 1,
    source: "SMOKE",
    complete: false,
    members: ["editor", "legal"].map((name) => ({
      external: "trial-" + name,
      account: identities[name].id,
      display: name === "editor" ? "陈晗" : "余晴",
      unit: "交付中心",
      role: name === "editor" ? "reviewer" : "partner",
    })),
  });
  await change("confirm", { proposal: Object.keys(view.proposals)[0] });
  const member = Object.keys(view.members).find(
    (k) => view.members[k].role === "partner",
  );
  await change(
    "verify",
    { member: owner, natural: "trial-owner", evidence: "synthetic check" },
    "editor",
  );
  await change("verify", {
    member,
    natural: "trial-partner",
    evidence: "synthetic check",
  });
  await change("project", { project });
  await change("agreement", {
    name: "澄海数字（合成）",
    partner: "trial-vendor",
    region: "GB",
    product: "AI",
    until: inHours(8),
  });
  await change("invite", {
    agreement: Object.keys(view.agreements)[0],
    member,
    project,
    lot: "01 包 · 客服试点",
    process: "P-01",
    region: "GB",
    product: "AI",
    actions: ["read", "claim", "report", "supply"],
    until: inHours(6),
  });
  const invite = Object.keys(view.invitations)[0];
  const route =
    "/api/commercial/opportunities/" + project + "/review-lab/partner";
  let review = await request(route);
  async function record(action, values, role = "admin") {
    review = await request(
      route,
      {
        action,
        revision: review.revision,
        idempotency_key: randomUUID(),
        params: { invite, ...values },
      },
      role,
    );
  }
  await record("bind", {
    host_registration: "GB:DEMO-A",
    partner_registration: "GB:DEMO-B",
    template: "subcontract",
    verified: true,
    evidence_ref: "Synthetic scope",
  });
  await record(
    "accept",
    { registration: "GB:DEMO-B", confirmed: true },
    "legal",
  );
  await record("attach", {
    reviewed: true,
    text: "合成示例 · 客服工单分流试点。请确认三个中心的脱敏抽检范围。",
  });
}
const cases = [
  [
    "followupCheck",
    "deal",
    "admin",
    "followup",
    "刷新记录",
    "Follow-up and cover",
  ],
  ["tenderCheck", "bid", "editor", "bid", "读取标包", "Bid review"],
  [
    "deliveryCheck",
    "service",
    "admin",
    "delivery",
    "刷新并重置",
    "Handoff and service review",
  ],
  [
    "evidenceCheck",
    "bid",
    "editor",
    "evidence",
    "刷新权限与版本",
    "Check the source",
  ],
  [
    "coachCheck",
    "practice",
    "editor",
    "coach",
    "重置并刷新",
    "Team practice & lessons",
  ],
  ["partnerCheck", "deal", "admin", "partner", "刷新权限", null],
  ["radar", null, "admin", "radar", "读取我的批次", null],
];
const btn = (page, name) => page.getByRole("button", { name, exact: true });
async function requestClick(p, button, endpoint, action) {
  const [result] = await Promise.all([
    p.waitForResponse(
      (r) =>
        new URL(r.url()).pathname.endsWith("/review-lab/" + endpoint) &&
        r.request().method() !== "OPTIONS" &&
        (!action ||
          (r.request().method() === "POST" &&
            r.request().postDataJSON()?.action === action)),
      { timeout: 12000 },
    ),
    button.click(),
  ]);
  assert.equal(result.status(), 200, "Unexpected review response");
  assert.match(result.headers()["cache-control"] || "", /no-store/);
  return result.json();
}
async function align(panel) {
  await panel.evaluate((el) =>
    el.scrollIntoView({
      block: "start",
      inline: "nearest",
      behavior: "instant",
    }),
  );
  await panel
    .page()
    .evaluate(() => window.scrollBy({ top: -90, behavior: "instant" }));
  await panel.page().waitForTimeout(150);
}
async function layout(p, panel) {
  await align(panel);
  const dimensions = await panel.evaluate((el) => {
    const doc = document.documentElement,
      rect = el.getBoundingClientRect();
    return {
      width: doc.clientWidth,
      overflow: Math.max(0, doc.scrollWidth - doc.clientWidth),
      panelOverflow: Math.max(0, el.scrollWidth - el.clientWidth),
      panelVisible:
        rect.width > 100 &&
        rect.right <= doc.clientWidth + 2 &&
        rect.left >= -2,
      rows: el.querySelectorAll("button").length,
    };
  });
  assert.ok(
    dimensions.panelVisible && dimensions.rows > 0,
    "Review area outside viewport",
  );
  assert.ok(
    dimensions.overflow < 3 && dimensions.panelOverflow < 3,
    "Wide content " + JSON.stringify(dimensions),
  );
  return dimensions;
}
async function radar(p, endpoint) {
  const jump = p.getByLabel("切换情报功能");
  if (await jump.isVisible()) await jump.selectOption("tracks");
  else await btn(p, "赛道监测").click();
  await btn(p, "采购跟进").click();
  await p.getByText(/跨页核查采购过程/).click();
  await p.getByText("商机复核 · Notice review", { exact: true }).click();
  const scope = p
    .locator("details")
    .filter({ has: p.getByText("商机复核 · Notice review", { exact: true }) })
    .last();
  const queue = await requestClick(p, btn(scope, "读取我的批次"), endpoint);
  if (queue.batch) await scope.getByText("更换批次", { exact: true }).click();
  for (const [label, value] of [
    ["采购国三字码", "FRA, DEU"],
    ["八位 CPV", "72000000"],
    ["开始日期", "2026-02-05"],
    ["结束日期", "2026-02-06"],
  ]) {
    await scope.getByLabel(label).fill(value);
  }
  // Local queue creation and pausing only. No external search, crawler or recheck.
  const planned = await requestClick(
    p,
    scope.getByRole("button", { name: /确认(保存|替换当前)批次/ }),
    endpoint,
  );
  assert.equal(planned.batch.budget, 4);
  const paused = await requestClick(p, btn(scope, "暂停批次"), endpoint);
  assert.equal(paused.batch.paused, true);
  await btn(scope, "继续批次").waitFor();
  return scope;
}
async function scenario(open, browser, engine, entry, narrow) {
  const [tool, project, role, endpoint, refresh, en] = entry;
  const width = narrow ? 320 : 1440,
    shot = [engine, tool, width].join("-") + ".png";
  let context,
    p,
    step = "login";
  try {
    const trial = await open(browser, role, {
      tab: tool === "radar" ? "intelligence" : "business",
      project,
      tool: "library",
      width,
      height: narrow ? 740 : 960,
      dark: narrow,
      touch: narrow,
    });
    context = trial.ctx;
    p = trial.p;
    p.setDefaultTimeout(8000);
    step = "review";
    let panel;
    if (tool === "radar") panel = await radar(p, endpoint);
    else {
      step = "tool-finder";
      const names = {
        followupCheck: "回访与代岗",
        tenderCheck: "标书核对",
        deliveryCheck: "启动与复验",
        evidenceCheck: "原文核对",
        coachCheck: "经验与练习",
        partnerCheck: "伙伴范围",
      };
      await p.locator('summary[aria-label="查找商机工具"]').click();
      const search = p.getByRole("combobox", { name: "搜索商机工具" });
      await search.fill(names[tool]);
      await search.press("Enter");
      await p.waitForURL((url) => url.searchParams.get("tool") === tool);
      step = "refresh";
      const switcher = p
        .getByRole("button", { name: /^(English|简体中文)$/ })
        .last();
      panel = switcher.locator("xpath=../..");
      const result = await requestClick(p, btn(panel, refresh), endpoint);
      step = "content";
      if (tool === "evidenceCheck") {
        step = "scan";
        await btn(panel, "扫描件复核").click();
        await requestClick(p, btn(panel, "选择原卷"), "scan");
        await btn(panel, "重读原卷").waitFor();
        await layout(p, panel);
        step = "runtime";
        // Only read the configuration. Do not request a live probe or model inference.
        const overview = await requestClick(
          p,
          btn(panel, "推理预检"),
          "runtime",
        );
        assert.equal(overview.status.profile, "native_rules");
        await panel.getByText(/试验配置 · 原生规则/).waitFor();
        await layout(p, panel);
        step = "source";
        await btn(panel, "查原文").click();
        await panel.getByLabel(/原文关键词/).fill("training");
        const found = await requestClick(
          p,
          btn(panel, "查找"),
          endpoint,
          "search",
        );
        assert.equal(found.total, 1, "Expected one synthetic source match");
        await btn(panel, "核对原段").waitFor();
      }
      if (tool === "deliveryCheck") {
        await btn(panel, "服务与续约").click();
        await btn(panel, "启动与验收").click();
      }
      if (tool === "coachCheck") {
        await btn(panel, "导师复核").click();
        await btn(panel, "分步练习").click();
      }
      if (tool === "partnerCheck") {
        assert.equal(result.items[0].status, "active");
        await requestClick(p, btn(panel, "重新鉴权并查看"), endpoint);
        await panel.getByText(/合成示例 · 客服工单分流试点/).waitFor();
      }
      if (tool === "tenderCheck") {
        await btn(panel, "重新读取").waitFor();
      }
      await panel.getByRole("heading").first().waitFor();
    }
    step = "layout";
    const zh = await layout(p, panel);
    await p.screenshot({ path: join(out, shot), animations: "disabled" });
    step = "language";
    await btn(panel, "English").click();
    if (en)
      await panel.getByRole("heading", { name: en, exact: true }).waitFor();
    else if (tool === "radar") await btn(panel, "Load my batch").waitFor();
    else await btn(panel, "Refresh access").waitFor();
    const english = await layout(p, panel);
    assert.deepEqual(trial.faults, [], "Unexpected browser error");
    return { engine, tool, width, ok: true, zh, english, shot };
  } catch (error) {
    if (p) {
      await p
        .screenshot({
          path: join(out, "debug-" + shot),
          animations: "disabled",
        })
        .catch(() => {});
    }
    const detail =
      error.name === "AssertionError"
        ? error.message.slice(0, 155)
        : error.name;
    return { engine, tool, width, step, ok: false, detail };
  } finally {
    await context?.close();
  }
}
async function runChecks() {
  const { launch, open, fixture, api } = await import("../r26/session.mjs");
  assert.match(api, /^http:\/\/127\.0\.0\.1:\d+$/);
  await partnerSeed(api, fixture);
  const results = [];
  const filter = process.env.AF_SMOKE_ONLY?.split(",");
  const selected = filter ? cases.filter((x) => filter.includes(x[0])) : cases;
  assert.ok(selected.length);
  for (const engine of ["chromium", "webkit"]) {
    if (process.env.AF_SMOKE_ENGINE && process.env.AF_SMOKE_ENGINE !== engine)
      continue;
    const browser = await launch(engine);
    try {
      for (const narrow of [false, true]) {
        if (
          process.env.AF_SMOKE_WIDTH &&
          process.env.AF_SMOKE_WIDTH !== String(narrow ? 320 : 1440)
        )
          continue;
        for (const entry of selected) {
          const result = await scenario(open, browser, engine, entry, narrow);
          console.log(
            result.engine,
            result.tool,
            result.width,
            result.ok ? "pass" : result.step + " " + result.detail,
          );
          results.push(result);
          writeFileSync(
            join(out, "checks.json"),
            JSON.stringify(results, null, 2) + "\n",
          );
        }
      }
    } finally {
      await browser.close();
    }
  }
  assert.ok(
    results.length && results.every((r) => r.ok),
    "One or more browser checks failed",
  );
}
await start();
