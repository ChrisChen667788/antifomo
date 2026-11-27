import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";
import { seedUxCase } from "./r7_ux_fixture.mjs";
import { seedRoleCase } from "./r7_roles_browser.mjs";
import { verifyAccess } from "./r7_access_browser.mjs";

export async function verifyRedesign({
  page,
  fixture,
  web,
  api,
  click,
  downloads,
  downloaded,
}) {
  assert.equal(fixture.synthetic, true);
  for (const address of [web, api])
    assert.equal(new URL(address).hostname, "127.0.0.1");
  const data = await seedUxCase(api, fixture);
  const service = await seedRoleCase(fixture, api);
  const folder = process.env.R7_BROWSER_SCREENSHOTS;
  if (folder) await fs.mkdir(folder, { recursive: true });
  const save = async (name) => {
    if (!folder) return;
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      await Promise.allSettled(document.getAnimations()
        .filter(animation => animation instanceof CSSTransition)
        .map(animation => animation.finished));
    });
    await page.screenshot({ path: path.join(folder, name + ".png") });
  };
  const mainText = (value) =>
    page.waitForFunction(
      (text) => document.querySelector("main")?.innerText.includes(text),
      {},
      value,
    );
  const tap = async (selector) => {
    const target = await page.waitForSelector(selector, { visible: true });
    await target.click();
    await target.dispose();
  };
  const route = async (params = {}, user = "seller") => {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams(params).toString();
    await page.goto(url.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, user, fixture.password);
  };
  const record = {
    tab: "business",
    opportunityId: data.deal,
    section: "overview",
  };
  const q = 'table[aria-label="商机工作队列"]';
  const lot = data.lots[1];
  const report = {
    edition: "2.36.2",
    database: "authenticated disposable SQLite",
    viewports: [],
  };
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const headers = {
    Authorization: "Bearer " + (await login.json()).access_token,
    "Content-Type": "application/json",
  };
  async function make(route, body) {
    const res = await fetch(api + route, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    assert.ok(res.ok, route + " " + res.status);
    return res.json();
  }
  const titles = [
    "城市轨道交通巡检平台改造",
    "园区能源管理系统升级",
    "医院文档治理服务采购",
    "制造质量追溯二期",
    "政务热线知识库服务",
    "数据治理与接口联调",
    "产业园运维服务续约",
    "公共服务语料归档",
  ];
  for (const [index, title] of titles.entries()) {
    const customer = await make("/api/commercial/accounts", {
      space_id: fixture.space_id,
      name: title.slice(0, 4) + "中心",
      signal_ids: [data.activeSignalId],
      idempotency_key: "2362-customer-" + index,
    });
    await make("/api/commercial/opportunities", {
      space_id: fixture.space_id,
      account_id: customer.id,
      signal_id: data.activeSignalId,
      title,
      owner_id: fixture.participants[index % 2 ? "sales" : "sa"],
      next_action: ["核实采购方签发主体", "联系供应商补齐证明"][index % 2],
      reason: "隔离设计验收",
      deadline: "2030-01-" + (12 + index) + "T09:00:00+08:00",
      idempotency_key: "2362-project-" + index,
    });
  }
  await page.setViewport({ width: 1440, height: 900 });
  await route();
  await page.waitForSelector(q);
  assert.equal(
    await page.$eval(".commercial-shell", (n) => n.dataset.workbench),
    "2.36.2",
  );
  report.complete_rows = await page.$$eval(
    q + " tr:has(th[scope=row])",
    (nodes) =>
      nodes.filter(
        (n) =>
          n.getBoundingClientRect().bottom <= innerHeight &&
          n.getBoundingClientRect().top >= 0,
      ).length,
  );
  assert.ok(
    report.complete_rows >= 6,
    "First viewport: " + report.complete_rows,
  );
  await save("queue-light");
  const targetProject = '[data-return-focus="open-' + data.deal + '"]';
  const pager = 'nav[aria-label="商机队列分页"]';
  let queuePage = 1;
  while (!(await page.$(targetProject))) {
    const status = await page.$eval(pager + " [role=status]", (item) => item.textContent);
    const next = await page.$(pager + " button:last-child:not(:disabled)");
    assert.ok(next, "Selected opportunity missing from all authorized pages");
    await next.click();
    await page.waitForFunction((selector, previous) =>
      document.querySelector(selector)?.textContent !== previous, {}, pager + " [role=status]", status);
    queuePage++;
  }
  report.opened_from_queue_page = queuePage;
  await tap(targetProject);
  await mainText("供应商授权书");
  await page.waitForSelector('[data-return-focus="cite-' + lot.bid + '"]', {
    visible: true,
  });
  await save("opportunity-light");
  for (const [width, height, scheme] of [
    [1440, 900, "light"],
    [1280, 800, "dark"],
    [390, 844, "light"],
    [640, 400, "light"],
  ]) {
    await page.setViewport({ width, height });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: scheme },
    ]);
    const bounds = await page.evaluate(() => ({
      width: innerWidth,
      scroll: document.documentElement.scrollWidth,
      actions: [...document.querySelectorAll("button")]
        .filter(
          (b) =>
            b.getClientRects().length &&
            /准备.*02.*首访/.test(
              b.getAttribute("aria-label") || b.textContent,
            ),
        )
        .map((b) => ({
          y: b.getBoundingClientRect().y,
          h: b.getBoundingClientRect().height,
        })),
    }));
    assert.ok(bounds.scroll <= width + 1, JSON.stringify(bounds));
    if (width === 390) {
      assert.ok(
        bounds.actions.some(
          (b) => b.y >= 0 && b.y + b.h <= height && b.h >= 44,
        ),
        JSON.stringify(bounds),
      );
      await save("opportunity-mobile");
    }
    if (width === 1280) await save("opportunity-dark");
    report.viewports.push({ height, theme: scheme, ...bounds });
  }
  await page.setViewport({ width: 1440, height: 900 });
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "light" },
  ]);
  const evidenceButton = await page.waitForFunction(() =>
    [...document.querySelectorAll("button")].find(
      (b) =>
        b.getClientRects().length &&
        /核对.*02.*原文/.test(b.getAttribute("aria-label") || b.innerText),
    ),
  );
  await evidenceButton.asElement().focus();
  await page.keyboard.press("Enter");
  await page.waitForSelector('[aria-label="证据侧阅"]');
  await mainText("展开全文与版本");
  assert.equal(new URL(page.url()).searchParams.get("rowId"), lot.row);
  assert.match(
    await page.$eval('[aria-label="证据侧阅"]', (n) => n.innerText),
    /供应商授权书/,
  );
  await save("lot-evidence");
  await click("展开全文与版本");
  await page.waitForSelector("dialog[open]");
  await page.keyboard.press("Escape");
  await page.goBack();
  await mainText("供应商授权书");
  assert.equal(new URL(page.url()).searchParams.get("rowId"), null);
  await page.goBack();
  await page.waitForSelector(q);
  await page.waitForFunction(
    (id) => document.activeElement?.dataset.returnFocus === "open-" + id,
    {},
    data.deal,
  );
  report.lot = {
    source_clicks: 2,
    full_text_additional_clicks: 1,
    package: "02",
    keyboard_and_return: true,
  };

  for (const [role, user] of [
    ["sales", "seller"],
    ["sa", "sa"],
  ]) {
    await route(
      {
        ...record,
        section: "presales",
        tool: "coaching",
        bidId: lot.bid,
        rowId: lot.row,
      },
      user,
    );
    const form = "form:has([name=question]):has([name=working_note])";
    await page.waitForSelector(form, { visible: true });
    await save("first-visit-" + role);
    const answer =
      role === "sa"
        ? "核实授权书覆盖的产品型号和有效期"
        : "向采购经办人核实认可的签发主体";
    await page.$eval(
      form,
      (f, [owner, action]) => {
        for (const [key, value] of Object.entries({
          question: action,
          next_action: action,
          owner_id: owner,
          due_at: "2030-01-15T10:00",
        })) {
          const el = f.elements.namedItem(key);
          Object.getOwnPropertyDescriptor(
            Object.getPrototypeOf(el),
            "value",
          ).set.call(el, value);
          el.dispatchEvent(
            new Event(el.tagName === "SELECT" ? "change" : "input", {
              bubbles: true,
            }),
          );
        }
      },
      [fixture.participants[role], answer],
    );
    const [post] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          r.url().endsWith("/coaching/first-visits"),
      ),
      click("登记跟进事项"),
    ]);
    assert.ok(post.ok(), String(post.status()));
    const saved = await post.json();
    await mainText(answer);
    const result = await fetch(
      api + "/api/commercial/opportunities/" + data.deal + "/assignments",
      { headers },
    );
    assert.equal(result.status, 200);
    assert.ok(
      (await result.json()).items.some(
        (a) => a.id === saved.data.assignment_id && a.title === answer,
      ),
    );
  }
  report.sales_and_presales_assignments = true;
  const { verifyVisitLatency } =
    await import("./r7_workbench_read_latency.mjs");
  report.visit_latency = await verifyVisitLatency({
    page,
    route,
    click,
    data,
    record,
  });
  const { verifyRadarChanges } = await import("./r7_redesign_radar.mjs");
  report.radar = await verifyRadarChanges({
    page,
    fixture,
    web,
    api,
    click,
    save,
  });

  await route({ tab: "evidence" });
  await mainText("第 02 包采购公告");
  await save("evidence-directory");
  await route({ tab: "service" });
  await click("团队未结");
  await mainText(service.title);
  await mainText("时限未知");
  await mainText("已暂停");
  await save("service-queue");
  await tap('[data-return-focus="case-' + service.ticket.id + '"]');
  await mainText(service.title);
  assert.equal(new URL(page.url()).searchParams.get("tool"), "fulfillment");
  await page.goBack();
  await mainText(service.title);
  report.service_returns_to_case = await page
    .waitForFunction(
      (k) => document.activeElement?.dataset.returnFocus === k,
      {},
      "case-" + service.ticket.id,
    )
    .then(() => true);

  const { verifyFulfillment } = await import("./r7_redesign_fulfillment.mjs");
  report.fulfillment = await verifyFulfillment({
    page,
    fixture,
    web,
    api,
    click,
    service,
    save,
  });
  await route({ tab: "outcomes" });
  await tap(".cu-outcome-filter summary");
  await page.select("select:has(option[value=rehearsal])", "rehearsal");
  await mainText("多用 3 分钟");
  await click("用时增加 1");
  await mainText("1 条符合条件");
  await save("outcomes");
  report.negative_cohort = true;
  const [exported] = await Promise.all([
    page.waitForResponse((response) =>
      new URL(response.url()).pathname.endsWith("/outcomes/export"),
    ),
    click("导出筛选明细"),
  ]);
  assert.equal(exported.status(), 200);
  assert.equal(new URL(exported.url()).searchParams.get("cohort"), "slower");
  const file = await downloaded(path.join(downloads, "岗位成效-rehearsal.csv"));
  const [columns, ...rows] = file
    .toString("utf8")
    .trim()
    .split(/\r?\n/)
    .map((line) => line.split(","));
  assert.equal(rows.length, 1);
  for (const [column, value] of Object.entries({
    environment: "rehearsal",
    filter_cohort: "slower",
  })) {
    assert.equal(rows[0][columns.indexOf(column)], value);
  }
  assert.equal(Number(rows[0][columns.indexOf("saved_minutes")]), -3);
  report.exported_negative_cohort = {
    rows: rows.length,
    saved_minutes: -3,
    cohort: "slower",
  };

  await route({ layout: "stable" });
  await page.waitForSelector('[data-workbench="2.36.1"]');
  await mainText("今日工作");
  await route({ layout: "classic" });
  await mainText("今日工作");
  assert.equal(
    await page.$eval(".commercial-shell", (n) =>
      n.hasAttribute("data-workbench"),
    ),
    false,
  );
  report.rollback = ["stable", "classic"];
  report.role_tools = await verifyAccess({
    page,
    fixture,
    web,
    api,
    click,
    toolsOnly: true,
    seeded: data,
  });
  const { verifyRedesignAccessibility } =
    await import("./r7_redesign_accessibility.mjs");
  report.accessibility = await verifyRedesignAccessibility({
    page,
    fixture,
    web,
    api,
    click,
    save,
    data,
  });
  const { verifyRedesignPermissions } =
    await import("./r7_redesign_permissions.mjs");
  report.permissions = await verifyRedesignPermissions({
    page,
    fixture,
    web,
    api,
    click,
    save,
  });
  const { checkQueueDensity } = await import("./r7_queue_density.mjs");
  report.selection = await checkQueueDensity({ page, web, fixture });
  return report;
}
