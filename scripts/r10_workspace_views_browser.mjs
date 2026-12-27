import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";
import { seedUxCase } from "./r7_ux_fixture.mjs";

const cases = [
  [
    "城市运营中心知识检索平台采购公告",
    "assigned",
    "请与采购经办人确认数据接入范围，首访前核对标包资格。",
  ],
  [
    "市属医院数字档案平台技术澄清",
    "needs_evidence",
    "确认医院内网接口与历史病案的检索授权。",
  ],
  [
    "工业园区设备知识库建设公告",
    "assigned",
    "销售与售前共同确认一期试点设备范围。",
  ],
  [
    "政务服务智能问答项目招标更正",
    "linked",
    "已核对项目范围，纳入本周商机复盘。",
  ],
  [
    "城建集团工程资料管理平台公告",
    "research_only",
    "收录电子文档交付的验收约束，供下次项目参考。",
  ],
  [
    "港区智慧巡检终端采购公告",
    "stopped",
    "本次采购限定终端硬件，现有产品范围不覆盖。",
  ],
];
async function seedInbox(api, fixture) {
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: "workspace-sales",
      password: fixture.password,
    }),
  });
  assert.equal(login.status, 200);
  const { access_token } = await login.json();
  async function post(route, body) {
    const res = await fetch(api + route, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + access_token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
    assert.ok(
      res.ok,
      route + " " + res.status + " " + (!res.ok ? await res.text() : ""),
    );
    return res.json();
  }
  const me = await fetch(api + "/api/me", {
    headers: { Authorization: "Bearer " + access_token },
  });
  assert.equal(me.status, 200);
  const { user_id: owner } = await me.json();
  const space = fixture.demo_sales_space;
  const source = await post("/api/intelligence/sources", {
    space_id: space,
    name: "公共采购与项目公告",
    entry_url: "https://tender.example/",
    approved_domains: ["tender.example"],
    kind: "procurement",
    status: "active",
    authorization_ref: "合成演练",
    idempotency_key: "workspace-source",
  });
  let selectedFollowUp;
  for (const [i, [title, status, reason]] of [...cases.entries()].reverse()) {
    const date = new Date();
    date.setUTCDate(date.getUTCDate() + i + 2);
    const day = date.toISOString().slice(0, 10);
    const followUp = day + "T10:00";
    if (i === 0) selectedFollowUp = followUp;
    const note = await post(
      "/api/intelligence/sources/" + source.id + "/imports",
      {
        title,
        url: "https://tender.example/workspace-" + i,
        body: [
          "采购人：华东公共服务中心",
          "项目编号：ZC-20" + i,
          "包号：02",
          "投标截止时间：" + day + " 17:00（北京时间）",
          "资格要求：投标人须提交实施方案及数据接口联调材料。",
        ].join("\n"),
        authorization_ref: "合成演练",
        idempotency_key: "workspace-signal-" + i,
      },
    );
    let deal;
    if (status === "linked") {
      const account = await post("/api/commercial/accounts", {
        space_id: space,
        name: "华东公共服务中心",
        signal_ids: [note.signals[0].id],
        idempotency_key: "workspace-account",
      });
      deal = await post("/api/commercial/opportunities", {
        space_id: space,
        account_id: account.id,
        signal_id: note.signals[0].id,
        title: "政务服务问答与检索平台采购",
        owner_id: owner,
        next_action: "核对授权范围并安排首次拜访",
        reason: "已登记采购资格要求",
        idempotency_key: "workspace-deal",
      });
    }
    await post(
      "/api/commercial/signal-inbox/" + note.signals[0].id + "/triage",
      {
        expected_revision: 0,
        idempotency_key: "workspace-triage-" + i,
        status,
        reason,
        owner_id: fixture.demo_members[i % 2],
        due_at: followUp + ":00+08:00",
        ...(status === "linked" ? { opportunity_id: deal.id } : {}),
      },
    );
  }
  return selectedFollowUp;
}

export async function verifyWorkspaceViews({
  page,
  web,
  api,
  fixture,
  receipt,
  click,
  production,
}) {
  for (const url of [web, api])
    assert.equal(new URL(url).hostname, "127.0.0.1");
  assert.ok(fixture.synthetic);
  const baseline = process.env.R10_BASELINE === "1";
  const dir = path.join(path.dirname(receipt), "screens");
  await fs.mkdir(dir, { recursive: true });
  await page.emulateMediaFeatures([
    { name: "prefers-reduced-motion", value: "reduce" },
  ]);
  await page.emulateTimezone("Asia/Shanghai");
  const project = await seedUxCase(api, fixture);
  const expectedLocalFollowUp = await seedInbox(api, fixture);
  const screens = [];
  const consoleErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  async function enter(query, username = "seller") {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({ space: fixture.space_id, ...query });
    await page.goto(url.href, { waitUntil: "domcontentloaded" });
    await signInFromForm(page, username, fixture.password);
  }
  async function theme(width, height, mode) {
    await page.setViewport({ width, height });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: mode },
      { name: "prefers-reduced-motion", value: "reduce" },
    ]);
    await page.waitForFunction(
      (m) => document.documentElement.dataset.afTheme === m,
      {},
      mode,
    );
  }
  async function capture(name) {
    await page.evaluate(() => {
      document.activeElement?.blur();
      window.scrollTo({ top: 0, left: 0, behavior: "instant" });
    });
    await page.waitForFunction(() => window.scrollY === 0);
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(async () => {
      const effects = document
        .getAnimations()
        .filter((a) => Number.isFinite(a.effect?.getComputedTiming().endTime));
      await Promise.allSettled(effects.map((a) => a.finished));
    });
    const metrics = await page.evaluate(() => ({
      viewport: [innerWidth, innerHeight],
      scroll_y: window.scrollY,
      page_width: document.documentElement.scrollWidth,
      theme: document.documentElement.dataset.afTheme,
      page_background: getComputedStyle(document.querySelector(".cu-main"))
        .backgroundColor,
      controls: [...document.querySelectorAll("section button")]
        .filter(
          (e) =>
            e.offsetHeight &&
            ["刷新队列", "返回列表"].includes(e.textContent.trim()),
        )
        .map((el) => ({
          text: el.textContent.trim(),
          background: getComputedStyle(el).backgroundColor,
          color: getComputedStyle(el).color,
        })),
    }));
    if (!baseline)
      assert.ok(
        metrics.page_width <= metrics.viewport[0] + 1,
        name + " overflows: " + JSON.stringify(metrics),
      );
    const filename = (baseline ? "before-" : "") + name + ".png";
    await page.screenshot({ path: path.join(dir, filename) });
    screens.push({ file: filename, ...metrics });
  }
  async function has(text) {
    await page.waitForFunction(
      (t) => document.querySelector("main")?.innerText.includes(t),
      {},
      text,
    );
  }
  await enter({ tab: "today" });
  await theme(1440, 960, "light");
  const dealButton = 'button[data-return-focus="open-' + project.deal + '"]';
  await page.waitForSelector('table[aria-label="商机工作队列"] tbody tr');
  await capture("queue-light");
  while (!(await page.$(dealButton))) {
    const next = await page.waitForFunction(() =>
      [
        ...document.querySelectorAll('nav[aria-label="商机队列分页"] button'),
      ].find((el) => !el.disabled && el.textContent === "下一页"),
    );
    await next.asElement().click();
    await next.dispose();
  }
  await page.click('button[data-return-focus="open-' + project.deal + '"]');
  await page.waitForSelector('table[aria-label="标包核查"] tbody tr');
  await capture("project-light");
  await enter(
    { tab: "intelligence", space: fixture.demo_sales_space },
    "workspace-sales",
  );
  await click("信号检索");
  await has(cases[0][0]);
  if (!baseline) {
    await page.waitForSelector('table[aria-label="信号检索结果"] tbody tr', {
      visible: true,
    });
    await click("应用检索条件");
    await has(cases[0][0]);
  }
  await capture("radar-search-light");
  await click("机会分派");
  await has(cases[0][0]);
  await click(cases[0][0], true);
  await page.waitForFunction(
    (reason) =>
      [...document.querySelectorAll("textarea")].some(
        (el) => el.value === reason,
      ),
    {},
    cases[0][2],
  );
  const localFollowUp = await page.$eval(
    'input[type="datetime-local"]',
    (el) => el.value,
  );
  let displayedDeadlines;
  if (!baseline) {
    displayedDeadlines = await page.$$eval(".af-record-facts div", (facts) =>
      Object.fromEntries(
        facts.map((fact) => [
          fact.querySelector("dt").textContent,
          fact.querySelector("dd").textContent,
        ]),
      ),
    );
    assert.match(displayedDeadlines["投标截止"], /17:00:00$/);
    assert.match(displayedDeadlines["跟进期限"], /10:00:00$/);
    assert.equal(
      localFollowUp,
      expectedLocalFollowUp,
      "follow-up time round trip in Asia/Shanghai",
    );
    const evidence = await page.waitForFunction(() =>
      document
        .querySelector(".af-record-evidence")
        ?.innerText.includes("投标人须提交实施方案"),
    );
    await evidence.dispose();
    await page.waitForFunction(() =>
      [...document.querySelectorAll("select")].some((el) =>
        el.selectedOptions[0]?.textContent.includes("陈宁"),
      ),
    );
  }
  await capture("dispatch-light");
  await theme(1280, 850, "dark");
  await capture("dispatch-dark");
  await theme(390, 844, "light");
  let narrowFocusReturns = [];
  if (baseline) {
    await capture("dispatch-mobile");
  } else {
    await page.waitForSelector('[aria-label="机会记录详情"]', {
      visible: true,
    });
    await capture("dispatch-mobile-detail");
    for (const width of [390, 800, 1024]) {
      await theme(width, width === 390 ? 844 : 850, "light");
      await click("返回列表");
      const selected =
        'table[aria-label="机会记录"] tr[data-current="true"] button';
      await page.waitForFunction(
        (s) => document.activeElement === document.querySelector(s),
        {},
        selected,
      );
      if (width === 390) await capture("dispatch-mobile");
      await page.focus(selected);
      await page.keyboard.press("Tab");
      await page.keyboard.down("Shift");
      await page.keyboard.press("Tab");
      await page.keyboard.up("Shift");
      assert.equal(
        await page.$eval(selected, (el) => document.activeElement === el),
        true,
      );
      await page.keyboard.press("Enter");
      await page.waitForFunction(
        () =>
          document.activeElement ===
          document.querySelector('[aria-label="机会记录详情"] h2'),
      );
      const dimensions = await page.evaluate(() => [
        innerWidth,
        document.documentElement.scrollWidth,
      ]);
      assert.ok(dimensions[1] <= dimensions[0] + 1, JSON.stringify(dimensions));
      narrowFocusReturns.push(width);
    }
    await click("返回列表");
  }
  await click("待我处理");
  await has(cases[0][0]);
  await click("全部机会");
  await has(cases[5][0]);
  assert.deepEqual(consoleErrors, []);
  return {
    build: production ? "production" : "development",
    mode: baseline ? "baseline" : "candidate",
    fixture: "synthetic records in a disposable team space",
    checked_at: new Date().toISOString(),
    timezone: await page.evaluate(
      () => Intl.DateTimeFormat().resolvedOptions().timeZone,
    ),
    signed_in: true,
    cases_seeded: cases.length,
    expected_local_follow_up: expectedLocalFollowUp,
    rendered_local_follow_up: localFollowUp,
    ...(displayedDeadlines ? { displayed_deadlines: displayedDeadlines } : {}),
    console_errors: consoleErrors.length,
    project_from_queue: true,
    dispatch_filters_switched: true,
    keyboard_return_checked_at_width: narrowFocusReturns,
    screens,
  };
}
