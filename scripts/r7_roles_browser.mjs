// Replays the same synthetic case through the archived and candidate UIs.
// The runner only permits requests to its disposable loopback servers.
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function seedRoleCase(fixture, api) {
  assert.equal(fixture.synthetic, true);
  assert.equal(new URL(api).hostname, "127.0.0.1");
  const tokens = new Map();
  async function request(user, method, url, data) {
    if (!tokens.has(user)) {
      const login = await fetch(api + "/api/commercial/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: user, password: fixture.password }),
      });
      assert.equal(login.status, 200);
      tokens.set(user, (await login.json()).access_token);
    }
    const res = await fetch(api + url, {
      method,
      headers: {
        Authorization: "Bearer " + tokens.get(user),
        "Content-Type": "application/json",
      },
      body: data ? JSON.stringify(data) : undefined,
    });
    assert.ok(
      res.ok,
      method +
        " " +
        url +
        " " +
        res.status +
        (res.ok ? "" : " " + (await res.text())),
    );
    return res.json();
  }
  const post = (actor, url, key, body) =>
    request(actor, "POST", url, { ...body, idempotency_key: "role-ux-" + key });
  const deal = "/api/commercial/opportunities/" + fixture.opportunity_id;
  const { scopes } = await request("seller", "GET", deal + "/fulfillment");
  const scope = scopes.find((s) => s.purpose === "internal");
  assert.ok(scope, "Fixture has an authorized frozen internal delivery");
  const contract = await post(
    "seller",
    deal + "/service-contracts",
    "contract",
    {
      contract_ref: "知识检索服务支持协议",
      sla_minutes: 360,
      calendar: "24x7",
      pause_while_waiting: true,
      expected_revision: 0,
    },
  );
  const base = {
    owner_id: fixture.participants.service,
    delivery_id: scope.delivery_id,
    delivery_revision: scope.revision,
    item_id: scope.item_id,
    purpose: scope.purpose,
    impact: "访问与检索验收等待客户核对",
  };
  const title = "验收环境访问待恢复";
  const ticket = await post("seller", deal + "/service-cases", "ticket", {
    ...base,
    title,
    contract: { id: contract.id, revision: contract.revision },
  });
  await post(
    "service",
    deal + "/service-cases/" + ticket.id + "/events",
    "wait",
    {
      action: "wait",
      note: "客户将在维护窗口开放验收环境",
      expected_revision: ticket.revision,
    },
  );
  await post("seller", deal + "/service-cases", "manual", {
    ...base,
    title: "外部数据接口时限待确认",
  });
  const running = await post("seller", deal + "/service-cases", "running", {
    ...base,
    title: "索引任务需要重新执行",
    contract: { id: contract.id, revision: contract.revision },
  });

  const source = await post("seller", "/api/intelligence/sources", "source", {
    space_id: fixture.space_id,
    name: "竞品离线技术规格（合成）",
    entry_url: "https://spec.example/",
    approved_domains: ["spec.example"],
    kind: "company",
    status: "active",
    authorization_ref: "隔离竞品规格",
  });
  const quote = "离线索引仅覆盖客户本地知识快照。";
  const [signal] = (
    await post(
      "seller",
      "/api/intelligence/sources/" + source.id + "/imports",
      "doc",
      {
        title: "离线授权范围",
        url: "https://spec.example/offline",
        body: quote,
        authorization_ref: "隔离演练",
      },
    )
  ).signals;
  const common = {
    space_id: fixture.space_id,
    opportunity_id: fixture.opportunity_id,
  };
  const body = "脱机使用时只能检索已经同步的索引。";
  const claim = await post("sa", "/api/commercial/capability-claims", "claim", {
    ...common,
    expected_revision: 0,
    title: "检索引擎的离线使用说明",
    body,
    scenario: "客户离线部署",
    usage_scope: "project",
    product_version: "4.2",
    subject_name: "示例检索服务",
    subject_type: "competitor",
    claim_type: "public_fact",
    limitations: "新增文档需连接后同步",
    expires_at: new Date(Date.now() + 7 * 86400000).toISOString(),
    sources: [
      {
        signal_id: signal.id,
        revision_id: signal.revision_id,
        span_id: signal.spans[0].id,
        quote: signal.spans[0].text,
      },
    ],
  });
  const review = "/api/commercial/knowledge-entries/" + claim.id + "/review";
  const approved = await post("seller", review, "review", {
    ...common,
    expected_revision: claim.revision,
    decision: "approve",
    reason: "已核实对应版本",
  });
  const objections = deal + "/sales-development/objections",
    question = "断网时，已入库文档还能查到吗？";
  await post("sa", objections, "objection", {
    objection: question,
    unresolved: "离线更新频率待核",
    entry_id: claim.id,
    entry_revision: approved.revision,
  });
  async function revoke() {
    await post("seller", review, "withdraw", {
      ...common,
      expected_revision: approved.revision,
      decision: "revoke",
      reason: "技术资料撤下，须重新核查",
    });
    await request("seller", "PATCH", "/api/intelligence/sources/" + source.id, {
      ...source.config,
      expected_revision: source.revision,
      access_revoked: true,
    });
  }

  const cases = fixture.case_opportunities.slice(0, 3).map((o, i) => ({
    opportunity_id: o.id,
    kind: ["ai", "digital", "insufficient"][i],
    difficulty: i === 0 ? "complex" : "routine",
  }));
  const pilotPath = "/api/commercial/spaces/" + fixture.space_id + "/pilot";
  const isoDay = (days) =>
    new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
  const pilot = await post("seller", pilotPath, "pilot", {
    title: "数字化项目支持效率演练",
    environment: "rehearsal",
    start_date: isoDay(-1),
    end_date: isoDay(6),
    participants: fixture.participants,
    cases,
    data_permission: "合成记录",
    baseline_tool: "原工作台",
    success_criteria: "按成对观察核对用时",
    exit_procedure: "负责人封存演练",
  });
  const pilotRoot = pilotPath + "/" + pilot.id;
  const signed = await post("seller", pilotRoot + "/confirm", "confirm", {
    expected_revision: pilot.revision,
    attestation: "rehearsal",
    note: "确认隔离数据",
  });
  await post("seller", pilotRoot + "/observation", "observe", {
    expected_revision: signed.revision,
    opportunity_id: cases[0].opportunity_id,
    outcome: "completed",
    result: 1,
    baseline_minutes: 10,
    assisted_minutes: 13,
    maintenance_minutes: 1,
    actual_cost_fen: 0,
    note: "核查依据多用三分钟",
  });
  return {
    ticket,
    running,
    title,
    quote,
    body,
    question,
    revoke,
    reportDeal: cases[0].opportunity_id,
    pilot,
  };
}

export async function verifyRoleJourneys({ page, fixture, web, api, click }) {
  const archived = process.argv.includes("--archived");
  const rollback = process.argv.includes("--classic");
  const modern = !archived && !rollback;
  const f = await seedRoleCase(fixture, api),
    folder = process.env.R7_BROWSER_SCREENSHOTS;
  if (folder) await fs.mkdir(folder, { recursive: true });
  const capture = async (name) => {
    if (folder)
      await page.screenshot({ path: path.join(folder, name + ".png") });
  };
  const see = (text) =>
    page.waitForFunction(
      (s) => document.querySelector("main")?.innerText.includes(s),
      {},
      text,
    );
  async function applyScheme(scheme) {
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: scheme },
    ]);
    await page.waitForFunction(
      (expected) =>
        matchMedia("(prefers-color-scheme: " + expected + ")").matches &&
        getComputedStyle(document.documentElement).colorScheme === expected,
      {},
      scheme,
    );
    await page.evaluate(async () => {
      await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      );
      await Promise.allSettled(
        document
          .getAnimations()
          .filter((animation) => animation instanceof CSSTransition)
          .map((animation) => animation.finished),
      );
    });
  }
  async function tap(selector) {
    const target = await page.waitForSelector(selector, { visible: true });
    await target.click();
    await target.dispose();
  }
  async function select(label, value) {
    const field = await page.waitForFunction(
      (n) =>
        [...document.querySelectorAll("label")]
          .find((l) => l.checkVisibility() && l.textContent.startsWith(n))
          ?.querySelector("select"),
      {},
      label,
    );
    await field.asElement().select(value);
    await field.dispose();
  }
  const focusKey = (key) => '[data-return-focus="' + key + '"]';
  const waitFocus = (key) =>
    page.waitForFunction(
      (k) => document.activeElement?.dataset.returnFocus === k,
      {},
      key,
    );
  const readChecks = { service: [], outcomes: [], objection: [] };
  await page.setViewport({ width: 1440, height: 900 });
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "light" },
  ]);
  if (rollback)
    await page.goto(web + "/commercial?layout=classic", {
      waitUntil: "networkidle2",
    });
  await signInFromForm(page, "seller", fixture.password);
  if (modern) await page.waitForSelector('[data-workbench="2.36.1"]');
  await click("服务队列");
  if (!archived) {
    await click("已关闭");
    readChecks.empty_themes = {};
    for (const scheme of ["dark", "light"]) {
      await applyScheme(scheme);
      await see("当前筛选下没有工单。");
      const state = await page.$eval(
        'section[aria-label="跨项目服务队列"]',
        (section) => ({
          filter: section.querySelector('button[aria-pressed="true"]')
            ?.textContent,
          rows: section.querySelectorAll(".cu-case-list > li").length,
          nextAction: [...section.querySelectorAll("button")].some(
            (b) => b.textContent.includes("查看团队未结工单") && !b.disabled,
          ),
        }),
      );
      assert.deepEqual(state, { filter: "已关闭", rows: 0, nextAction: true });
      readChecks.empty_themes[scheme] = state;
      await capture("service-empty-" + scheme);
    }
  }
  await click("团队未结");
  await see(f.title);
  if (modern) {
    await see("暂停 · 等待客户反馈");
    await see("合同计时待核");
  }
  await capture("service-team");
  if (modern) {
    readChecks.service_viewports = [];
    for (const [width, height, scheme] of [
      [1280, 800, "dark"],
      [390, 844, "light"],
    ]) {
      await page.setViewport({ width, height });
      await applyScheme(scheme);
      await see("暂停 · 等待客户反馈");
      const dimensions = await page.evaluate(() => {
        const context = document.createElement("canvas").getContext("2d");
        function luminance(css) {
          context.fillStyle = css;
          context.fillRect(0, 0, 1, 1);
          const channels = [...context.getImageData(0, 0, 1, 1).data]
            .slice(0, 3)
            .map((n) => n / 255)
            .map((n) =>
              n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4,
            );
          return (
            channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
          );
        }
        const contrast = {};
        for (const button of document.querySelectorAll(
          ".cu-filter-bar button[aria-pressed]",
        )) {
          const css = getComputedStyle(button);
          const values = [
            luminance(css.color),
            luminance(css.backgroundColor),
          ].sort((a, b) => b - a);
          contrast[
            button.getAttribute("aria-pressed") === "true"
              ? "selected"
              : "resting"
          ] = +((values[0] + 0.05) / (values[1] + 0.05)).toFixed(2);
        }
        return {
          viewport: document.documentElement.clientWidth,
          page: document.documentElement.scrollWidth,
          scheme: getComputedStyle(document.documentElement).colorScheme,
          contrast,
        };
      });
      for (const value of Object.values(dimensions.contrast))
        assert.ok(value >= 4.5, JSON.stringify(dimensions));
      assert.ok(
        dimensions.page <= dimensions.viewport + 1,
        JSON.stringify(dimensions),
      );
      assert.ok(dimensions.scheme.includes(scheme), JSON.stringify(dimensions));
      readChecks.service_viewports.push({ width, height, ...dimensions });
      await capture("service-team-" + scheme + "-" + width);
    }
    await page.setViewport({ width: 1440, height: 900 });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: "light" },
    ]);
    for (let i = 0; i < 3; i++) {
      await click(f.title);
      await see("交付依据");
      await see(f.title);
      assert.equal(new URL(page.url()).searchParams.get("caseId"), f.ticket.id);
      await click("查看合同履约");
      await see("恢复后排期");
      assert.equal(new URL(page.url()).searchParams.get("caseId"), f.ticket.id);
      if (i === 0) await capture("service-paused-clock");
      await click("返回上一页", true);
      await waitFocus("contract-" + f.ticket.id);
      await click("返回上一页", true);
      await waitFocus("case-" + f.ticket.id);
      assert.ok(
        await page.$eval('button[aria-pressed="true"]', () =>
          [...document.querySelectorAll('button[aria-pressed="true"]')].some(
            (b) => b.textContent === "团队未结",
          ),
        ),
      );
      readChecks.service.push(
        "同工单合同诊断、两次返回、团队未结筛选和工单焦点",
      );
    }
    await click("索引任务需要重新执行");
    await click("查看合同履约");
    await see("计时中");
    await page.waitForFunction(() =>
      /履约截止（北京时间）\d/.test(document.querySelector("main").innerText),
    );
    readChecks.service.push(
      "运行中合同显示服务端北京时间截止，无合同行显示待核",
    );
    await click("返回上一页", true);
    await click("返回上一页", true);
    await waitFocus("case-" + f.running.id);
  }
  if (modern) await click("空间管理");
  await click("岗位成效");
  await select("试点环境", "rehearsal");
  await select("案例难度", "complex");
  await see("节时 -3 分钟");
  await capture("filtered-role-outcomes");
  if (modern) {
    const key = "observation-" + f.pilot.id + "-" + f.reportDeal + "-sales";
    for (let i = 0; i < 3; i++) {
      await tap(focusKey(key));
      await page.waitForSelector('nav[aria-label="商机分区"]');
      assert.equal(
        new URL(page.url()).searchParams.get("opportunityId"),
        f.reportDeal,
      );
      await click("返回上一页", true);
      await waitFocus(key);
      const filters = await page.$$eval(
        'section[aria-label="岗位成效复盘"] select',
        (options) => options.map((o) => o.value),
      );
      assert.deepEqual(filters, ["rehearsal", "complex"]);
      assert.ok(
        await page.$eval(
          focusKey(key),
          (b) => b.closest("[data-selected]").dataset.selected === "true",
        ),
      );
      readChecks.outcomes.push(
        "回到同一岗位明细，复核环境、难度、焦点和选中行",
      );
    }
  }
  await click("客户与商机");
  await click(fixture.opportunity_title, true);
  if (modern) await click("售前与投标");
  await click("竞品异议");
  await see(f.question);
  await see(f.body);
  const disclosure = await page.waitForFunction(() =>
    [...document.querySelectorAll("summary")].find((s) =>
      s.textContent.includes("检索引擎的离线使用说明"),
    ),
  );
  await disclosure.asElement().click();
  await see(f.quote);
  await capture("objection-supported");
  await f.revoke();
  await click("重新核对依据");
  await see("重新选取有效依据后再答复。");
  const readResidue = () =>
    page.evaluate(
      (markers) => {
        const main = document.querySelector("main");
        return Object.fromEntries(
          Object.entries(markers).map(([kind, needle]) => [
            kind,
            [...main.querySelectorAll("*")]
              .filter(
                (node) =>
                  [...node.childNodes].some(
                    (child) =>
                      child.nodeType === 3 &&
                      child.textContent.includes(needle),
                  ) ||
                  (node.matches("input, textarea, select") &&
                    node.value.includes(needle)) ||
                  [...node.attributes].some((attribute) =>
                    attribute.value.includes(needle),
                  ),
              )
              .map((node) =>
                [
                  node.tagName,
                  node.closest("fieldset")?.querySelector("legend")
                    ?.textContent,
                ]
                  .filter(Boolean)
                  .join(" · "),
              ),
          ]),
        );
      },
      { reply: f.body, question: f.question, quotation: f.quote },
    );
  readChecks.revoked_dom_matches = await readResidue();
  if (!archived) {
    readChecks.revoked_themes = {};
    for (const scheme of ["dark", "light"]) {
      await applyScheme(scheme);
      await see("重新选取有效依据后再答复。");
      const residue = await readResidue();
      assert.deepEqual(residue, { reply: [], question: [], quotation: [] });
      readChecks.revoked_themes[scheme] = residue;
      await capture("objection-withdrawn-" + scheme);
    }
  }
  await capture("objection-withdrawn");
  readChecks.objection.push(
    "独立复核通过 → 展开源引文 → 撤回依据和来源权限 → 重新读取；逐项检查原问、答复与引文",
  );
  return {
    edition: archived ? "2.36" : rollback ? "2.36.1-classic" : "2.36.1",
    database: "disposable SQLite over authenticated loopback HTTP",
    checks: readChecks,
  };
}
