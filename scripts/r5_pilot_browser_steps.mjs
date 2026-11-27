import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { setTimeout as delay } from "node:timers/promises";
import { signInFromForm } from "./r5_browser_signin.mjs";

async function restoreJourney(page, trigger, fixture) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "af-pilot-read-"));
  const dest = path.join(root, "restored");
  const cli = fileURLToPath(
    new URL("./r5_workspace_archive.py", import.meta.url),
  );
  const raw = path.join(root, "workspace-" + fixture.space_id + ".zip");
  const cdp = await page.createCDPSession();
  let server, reader;
  try {
    await cdp.send("Page.setDownloadBehavior", {
      behavior: "allow",
      downloadPath: root,
    });
    const digest = await trigger();
    for (let n = 0; n < 150; n++) {
      try {
        await fs.access(raw);
        break;
      } catch (e) {
        if (e.code !== "ENOENT") throw e;
      }
      await delay(100);
    }
    const { stdout } = await promisify(execFile)("python3", [
      cli,
      "restore",
      raw,
      dest,
    ]);
    const receipt = JSON.parse(stdout);
    assert.equal(receipt.digest, digest);
    assert(
      receipt.counts.service_case >= 1 &&
        receipt.counts.quality_sample >= 1 &&
        receipt.counts.commercial_pilot >= 1,
    );
    async function readback(role, action, ...args) {
      const credential = path.join(
        dest,
        "credentials",
        fixture.participants[role] + ".json",
      );
      const { stdout } = await promisify(execFile)("python3", [
        cli,
        action,
        dest,
        credential,
        ...args,
      ]);
      return JSON.parse(stdout);
    }
    const rows = await readback("sales", "list", "--kind", "commercial_pilot");
    const last = rows.reduce((a, b) => (a.revision > b.revision ? a : b));
    const pilot = (await readback("sales", "show", "commercial_pilot", last.id))
      .content.data;
    assert.deepEqual(pilot.participants, fixture.participants);
    assert(
      Object.values(pilot.confirmations).every(
        (c) => c.attestation === "rehearsal",
      ),
    );
    assert.equal(pilot.cases.length, 3);
    const insufficient = pilot.cases.find((c) => c.kind === "insufficient");
    const opp = (
      await readback("sa", "show", "opportunity", insufficient.opportunity_id)
    ).content;
    const source = (await readback("sa", "show", "signal", opp.signal_id))
      .content;
    assert(source.spans.some((s) => s.text.includes("未提供招采原件")));
    const excluded = pilot.decisions.at(-1).quality;
    assert(["insufficient", "blocked"].includes(excluded.status));
    assert(excluded.missing.length + excluded.reasons.length > 0);
    const samples = await readback("sales", "list", "--kind", "quality_sample");
    let missingModel = 0,
      missingHuman = 0;
    for (const id of new Set(samples.map((s) => s.id))) {
      const sample = (await readback("sales", "show", "quality_sample", id))
        .content;
      for (const o of sample.data.observations) {
        if (o.model_cost_minor === null) missingModel++;
        if (o.human_cost_minor === null) missingHuman++;
      }
    }
    assert(
      missingModel > 0 && missingHuman > 0,
      "Unmeasured cost must remain unknown after restore",
    );
    server = spawn("python3", [cli, "serve", dest, "--port", "0"], {
      stdio: ["ignore", "pipe", "inherit"],
    });
    const lines = createInterface({ input: server.stdout });
    const [line] = await once(lines, "line", {
      signal: AbortSignal.timeout(15000),
    });
    const { url } = JSON.parse(line);
    reader = await page.browser().newPage();
    await reader.goto(url);
    const token = JSON.parse(
      await fs.readFile(
        path.join(dest, "credentials", fixture.participants.service + ".json"),
        "utf8",
      ),
    ).token;
    await reader.type("#token", token);
    await reader.select("#kind", "service_case");
    await reader.click("form button");
    await reader.waitForSelector('nav button[data-kind="service_case"]');
    await reader.click('nav button[data-kind="service_case"]');
    await reader.waitForFunction(
      () =>
        document.querySelector("#detail").textContent.includes("验收依据") &&
        document.querySelector("#detail").textContent.includes("处理记录"),
    );
    return {
      digest,
      verified_member_views: receipt.verified_views,
      verified_references: receipt.verified_references,
      service_records: receipt.counts.service_case,
      quality_records: receipt.counts.quality_sample,
      pilot_versions: receipt.counts.commercial_pilot,
      service_member_read_baseline_in_browser: true,
      role_confirmations: Object.keys(pilot.confirmations).sort(),
      insufficient_case_has_original_qualification_evidence: false,
      quality_gate: excluded.status,
      quality_gate_reasons: [...excluded.missing, ...excluded.reasons],
      missing_cost_observations: { model: missingModel, human: missingHuman },
    };
  } finally {
    await cdp.detach();
    if (reader) await reader.close();
    if (server && server.exitCode === null && server.signalCode === null) {
      server.kill();
      await once(server, "exit").catch(() => {});
    }
    await fs.rm(root, { recursive: true, force: true });
  }
}

async function incompleteCase(api, fixture) {
  const session = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(session.status, 200);
  const token = (await session.json()).access_token;
  async function request(route, body) {
    const res = await fetch(api + route, {
      method: body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    assert(res.ok, "Fixture request " + route + " returned " + res.status);
    return res.json();
  }
  const original = await request(
    "/api/commercial/opportunities/" + fixture.opportunity_id,
  );
  const source = await request(
    "/api/intelligence/signals/" + original.signal_id,
  );
  assert.equal(new URL(source.url).hostname, "fixture.example");
  const imported = await request(
    "/api/intelligence/sources/" + source.source_id + "/imports",
    {
      url: "https://fixture.example/pilot/qualification-pending",
      title: "测试线索：采购资格待补件",
      body: "业务方口头询问企业数字化项目；未提供招采原件、资格条款、预算和提交日期。待取得正式公告后再做投标判断。",
      idempotency_key: "pilot-qualification",
      authorization_ref: "synthetic case",
    },
  );
  const signal = imported.signals[0];
  assert(signal.spans.some((s) => s.text.includes("未提供招采原件")));
  const attachments = await request(
    "/api/intelligence/signals/" + signal.id + "/attachments",
  );
  assert.equal(attachments.items.length, 0);
  return request("/api/commercial/opportunities", {
    space_id: fixture.space_id,
    account_id: original.account_id,
    signal_id: signal.id,
    title: "合成线索：采购资格依据待补",
    next_action: "向采购方索要公告原件与资格条款",
    owner_id: fixture.participants.sales,
    reason: "已发现需求，但缺资格条款与原件",
    idempotency_key: "pilot-qualification",
  });
}

export async function runPilotJourney({ page, fixture, web, api, capture }) {
  assert.equal(fixture.synthetic, true);
  for (const u of [web, api])
    assert(["localhost", "127.0.0.1"].includes(new URL(u).hostname));
  const roleKeys = ["sales", "sa", "delivery", "service"];
  const roles = ["销售", "售前", "交付", "服务"];
  const types = ["适合 AI 的项目", "常规数字化项目", "资料不足项目"];
  const units = ["准备时长（分钟）", "遗漏项数", "交接退回数", "工单重开数"];
  const projects = [
    fixture.case_opportunities.find((p) => p.route === "ai"),
    fixture.case_opportunities.find((p) => p.route === "data"),
    await incompleteCase(api, fixture),
  ];
  assert.equal(new Set(projects.map((p) => p.id)).size, 3);
  const title = "港区巡检项目四岗试点（演练）";
  async function click(label, tag = "button", scope = "") {
    const t = await page.waitForFunction(
      (l, tag, name) => {
        const parent = name
          ? [...document.querySelectorAll("article")].find(
              (a) => a.querySelector("h3")?.textContent === name,
            )
          : document;
        return (
          parent &&
          [...parent.querySelectorAll(tag)].find(
            (b) =>
              !b.disabled &&
              b.getClientRects().length &&
              b.textContent.trim() === l,
          )
        );
      },
      {},
      label,
      tag,
      scope,
    );
    await t.asElement().click();
    await t.dispose();
  }
  async function field(label, value, scope = "") {
    const el = await page.waitForFunction(
      (label, value, scope) => {
        const parent = scope
          ? [...document.querySelectorAll("article")].find(
              (a) => a.querySelector("h3")?.textContent === scope,
            )
          : document;
        if (!parent) return false;
        return [...parent.querySelectorAll("label")]
          .filter((l) => l.firstChild?.textContent.trim() === label)
          .map((l) => l.querySelector("input,textarea,select"))
          .find(
            (e) =>
              e?.getClientRects().length &&
              (e.tagName !== "SELECT" ||
                [...e.options].some((o) => o.value === value)),
          );
      },
      {},
      label,
      String(value),
      scope,
    );
    await el.asElement().evaluate((e, v) => {
      const proto =
        e.tagName === "SELECT"
          ? HTMLSelectElement.prototype
          : e.tagName === "TEXTAREA"
            ? HTMLTextAreaElement.prototype
            : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(e, v);
      e.dispatchEvent(
        new Event(e.tagName === "SELECT" ? "change" : "input", {
          bubbles: true,
        }),
      );
    }, String(value));
    await el.dispose();
  }
  async function save(suffix, label, scope = "") {
    const pending = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith(suffix),
    );
    await click(label, "button", scope);
    const r = await pending;
    assert.equal(r.status(), 200, "pilot action " + suffix);
    await page.waitForNetworkIdle();
    return r.json();
  }
  async function switchTo(username) {
    await click("退出登录");
    await signInFromForm(page, username, fixture.password);
    await click("试点与交接");
  }
  await switchTo("seller");
  await click("登记试点范围与岗位", "summary");
  for (const [label, value] of [
    ["试点名称", title],
    ["试点环境", "rehearsal"],
    ["开始日期", "2026-11-18"],
    ["结束日期", "2026-12-18"],
    ["数据范围及授权依据", "隔离演练样本"],
    ["旧工具或流程", "原岗位工作记录"],
    ["完成与复核标准", "三个场景可交接并读回"],
    ["退出和故障责任", "空间负责人停调度并核对未决动作"],
  ])
    await field(label, value);
  for (let i = 0; i < 4; i++)
    await field(roles[i] + "代表", fixture.participants[roleKeys[i]]);
  for (let i = 0; i < 3; i++) {
    await field(types[i], projects[i].id);
    await field(types[i] + "难度", i === 2 ? "uncertain" : "routine");
  }
  const created = await save("/pilot", "保存试点范围");
  let current = created;
  for (let i = 0; i < 4; i++) {
    if (i) await switchTo(roleKeys[i]);
    await field("我的范围确认说明", "本人合成账号已读试点范围", title);
    await save("/confirm", "确认我的试点范围", title);
    await click("登记我的任务结果", "summary", title);
    for (const [label, value] of [
      ["试点案例", projects[i % 3].id],
      ["结果", "completed"],
      ["旧流程" + units[i] + "（可留空）", String(10 + i)],
      ["本次" + units[i], String(8 + i)],
      ["额外维护分钟数", "1"],
      ["任务证据、人工修订与例外", "合成观察：已核对责任人和原文"],
    ])
      await field(label, value, title);
    current = await save("/observation", "保存我的结果", title);
  }
  await switchTo("seller");
  await click("记录负责人决定", "summary", title);
  await field("决定", "revise", title);
  await field("依据与代价", "保留流程，等待独立现场观测。", title);
  await field("责任人和复核安排", "岗位负责人下次复核", title);
  const decision = await save("/decision", "保存试点决定", title);
  await capture?.("pilot-and-handoff");
  const restored = await restoreJourney(
    page,
    async () => {
      const pending = page.waitForResponse(
        (r) =>
          r.request().method() === "GET" &&
          new URL(r.url()).pathname.endsWith("/pilot/archive"),
      );
      await click("下载工作区归档");
      const archive = await pending;
      assert.equal(archive.status(), 200);
      const digest = archive.headers()["x-content-digest"];
      assert.match(digest, /^[a-f0-9]{64}$/);
      return digest;
    },
    fixture,
  );
  return {
    participants: Object.keys(current.data.confirmations).length,
    observations: current.data.observations.length,
    decision: decision.data.decisions.at(-1).choice,
    restored,
    manifest_verified_header: true,
    scope: "rehearsal",
    human_signoffs: 0,
  };
}
