import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyTracks({
  page,
  web,
  api,
  fixture,
  receipt,
  click,
  production,
  stable,
}) {
  const space = fixture.demo_sales_space;
  const notice = "公共服务中心知识库平台采购公告";
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: "workspace-sales",
      password: fixture.password,
    }),
  });
  assert.equal(login.status, 200);
  const headers = {
    Authorization: "Bearer " + (await login.json()).access_token,
    "Content-Type": "application/json",
  };
  const src = await fetch(api + "/api/intelligence/sources", {
    method: "POST",
    headers,
    body: JSON.stringify({
      space_id: space,
      name: "公共采购演练栏目",
      entry_url: "https://notice.example/industry/notice",
      kind: "procurement",
      approved_domains: ["notice.example"],
      status: "active",
      authorization_ref: "隔离演练",
      idempotency_key: "browser-demo-origin",
    }),
  });
  assert.equal(src.status, 201);
  const homepage = web + "/commercial?tab=intelligence&space=" + space;
  await page.goto(homepage, { waitUntil: "domcontentloaded" });
  await signInFromForm(page, "workspace-sales", fixture.password);
  async function field(label, value) {
    const el = await page.waitForFunction(
      (name) =>
        [...document.querySelectorAll("label")]
          .find(
            (el) =>
              el.querySelector("input,select,textarea") &&
              (el.querySelector("span")?.textContent.trim() === name ||
                el.textContent.trim().startsWith(name)),
          )
          ?.querySelector("input,select,textarea"),
      {},
      label,
    );
    await page.evaluate(
      (element, val) => {
        const ctor =
          element instanceof HTMLInputElement
            ? HTMLInputElement
            : element instanceof HTMLSelectElement
              ? HTMLSelectElement
              : HTMLTextAreaElement;
        Object.getOwnPropertyDescriptor(ctor.prototype, "value").set.call(
          element,
          val,
        );
        element.dispatchEvent(
          new Event(ctor === HTMLSelectElement ? "change" : "input", {
            bubbles: true,
          }),
        );
      },
      el,
      value,
    );
    await el.dispose();
  }
  await click("来源与健康");
  const directoryControl = await page.waitForFunction(() =>
    [...document.querySelectorAll("summary")].find(
      (s) => s.textContent === "官方栏目目录",
    ),
  );
  await directoryControl.asElement().click();
  await page.waitForFunction(() =>
    [...document.querySelectorAll("option")].some((o) => o.value === "hebut"),
  );
  await field("选择官方栏目", "hebut");
  await field("本团队的采集依据", "隔离演练登记公开采购栏目");
  const installed = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" && r.url().endsWith("/hebut/register"),
  );
  await click("登记此栏目");
  const installedResponse = await installed;
  assert.equal(installedResponse.status(), 200);
  assert.equal((await installedResponse.json()).config.parser_key, "hebut");
  await click("赛道监测");
  await click("新建订阅");
  await field("订阅名称", "企业知识管理");
  await field("赛道关键词", "知识库");
  const box = await page.waitForFunction(() =>
    [...document.querySelectorAll("label")]
      .find((el) => el.textContent.trim() === "公共采购演练栏目")
      ?.querySelector("input[type=checkbox]"),
  );
  await box.asElement().click();
  await click("保存订阅");
  await click("立即试搜");
  const result = await page.waitForFunction(
    (title) =>
      [...document.querySelectorAll("summary")].find((s) =>
        s.textContent.includes(title),
      ),
    {},
    notice,
  );
  await result.asElement().click();
  const directory = path.join(path.dirname(receipt), "screens");
  await fs.mkdir(directory, { recursive: true });
  const screens = [];
  async function capture(name) {
    await page.screenshot({ path: path.join(directory, name + ".png") });
    screens.push(name + ".png");
  }
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "light" },
    { name: "prefers-reduced-motion", value: "reduce" },
  ]);
  await result
    .asElement()
    .evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.waitForFunction(
    () => document.documentElement.dataset.afTheme === "light",
  );
  await capture("track-run");
  await click("进入岗位协作");
  await page.waitForSelector('[aria-label="项目办理详情"] form');
  await field("办理动作", "claim");
  const saved = page.waitForResponse(
    (r) => r.url().endsWith("/actions") && r.request().method() === "POST",
  );
  await click("认领");
  const res = await saved;
  assert.equal(res.status(), 200);
  await page.waitForFunction(() =>
    document
      .querySelector('[aria-label="项目办理详情"]')
      ?.textContent.includes("已认领"),
  );
  await field("办理动作", "handoff");
  await field("接手岗位", "presales");
  await page.waitForFunction(
    (uid) =>
      [...document.querySelectorAll("option")].some((o) => o.value === uid),
    {},
    fixture.demo_members[1],
  );
  await field("接手人", fixture.demo_members[1]);
  await field("办理说明", "请核对标包 01 的实施案例与截止时间");
  const sent = page.waitForResponse(
    (r) => r.url().endsWith("/actions") && r.request().method() === "POST",
  );
  await click("移交");
  assert.equal((await sent).status(), 200);
  await page.waitForFunction(() => document.body.innerText.includes("待接手"));
  await page.waitForFunction(() =>
    [...document.querySelectorAll('[aria-label="项目办理详情"] li')].some(
      (el) => el.textContent.includes("请核对标包 01"),
    ),
  );
  await page.$eval('[aria-label="项目办理详情"] h3', (el) =>
    el.scrollIntoView({ block: "start" }),
  );
  await capture("role-handoff");
  const layouts = [];
  const originalViewport = page.viewport();
  for (const [width, height, mode, name] of [
    [390, 844, "light", "radar-mobile"],
    [800, 900, "dark", "radar-dark"],
  ]) {
    await page.setViewport({ width, height });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: mode },
      { name: "prefers-reduced-motion", value: "reduce" },
    ]);
    await page.waitForFunction(
      (want) => document.documentElement.dataset.afTheme === want,
      {},
      mode,
    );
    const region = await page.waitForSelector(
      '[aria-label="可横向滚动的项目队列"]',
    );
    await region.focus();
    const layout = await region.evaluate((node) => ({
      width: innerWidth,
      pageWidth: document.documentElement.scrollWidth,
      tableWidth: node.scrollWidth,
      visibleTableWidth: node.clientWidth,
      headers: [...node.querySelectorAll("th")].map((th) =>
        th.textContent.trim(),
      ),
      theme: document.documentElement.dataset.afTheme,
      keyboardFocus: document.activeElement === node,
      rowAvailable: [...node.querySelectorAll("tbody button")].some(
        (button) => button.textContent.trim().length > 0,
      ),
    }));
    assert.ok(layout.pageWidth <= width + 1, "项目队列出现页面级横向溢出");
    assert.ok(
      layout.keyboardFocus &&
        layout.rowAvailable &&
        layout.headers.includes("公告名称"),
    );
    layouts.push(layout);
    await capture(name);
  }
  await page.emulateMediaFeatures([]);
  if (originalViewport) await page.setViewport(originalViewport);
  const accounts = await page.browser().createBrowserContext();
  const next = await accounts.newPage();
  await next.setViewport({ width: 1280, height: 900 });
  await next.goto(homepage, { waitUntil: "domcontentloaded" });
  await signInFromForm(next, "workspace-sa", fixture.password);
  async function press(name) {
    const found = await next.waitForFunction(
      (want) =>
        [...document.querySelectorAll("button")].find(
          (b) =>
            !b.disabled && b.checkVisibility() && b.textContent.trim() === want,
        ),
      {},
      name,
    );
    await found.asElement().click();
  }
  await press("岗位协作");
  await press(notice);
  const ac = await next.waitForFunction(() =>
    [...document.querySelectorAll("select")].find((s) =>
      [...s.options].some((o) => o.value === "accept"),
    ),
  );
  await ac.asElement().select("accept");
  const received = next.waitForResponse(
    (r) => r.url().endsWith("/actions") && r.request().method() === "POST",
  );
  await press("接收");
  assert.equal((await received).status(), 200);
  await next.waitForFunction(() => document.body.innerText.includes("已接手"));
  await accounts.close();
  const board = await fetch(
    api + "/api/commercial/spaces/" + space + "/radar-work/board",
    { headers },
  );
  assert.equal(board.status, 200);
  const readBack = await board.json();
  const item = readBack.rows.find((x) => x.title === notice);
  assert.equal(item.status, "accepted");
  assert.equal(item.owner_id, fixture.demo_members[1]);
  return {
    verified_at: new Date().toISOString(),
    build: production ? "production" : "development",
    synthetic: true,
    layout: stable ? "stable" : "candidate",
    signed_in_roles: ["sales", "presales"],
    milestones: [
      "register_official_column",
      "create_subscription",
      "scan_registered_origin",
      "read_candidate_evidence",
      "open_same_signal",
      "claim",
      "handoff",
      "accept_as_recipient",
      "read_back_owner",
    ],
    accepted: readBack.metrics.accepted,
    layouts,
    screens,
  };
}
