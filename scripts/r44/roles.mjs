// Synthetic, browser-only rehearsal of the prompts in study/main.js.
// Run inside the disposable R26 fixture, after the 80-row tender is imported.
import { mkdirSync, writeFileSync } from "node:fs";
import { open, launch } from "../r26/session.mjs";
import assert from "node:assert/strict";

const dir = "roles";
mkdirSync(dir, { recursive: true });
const report = {
  kind: "synthetic-ui-only",
  method:
    "Isolated signed-in Chromium desktop. Fresh context per task. Timer starts on task-ready screen, excludes seeding, sign-in, lot preparation and screenshot time. These are scripted durations, not productivity data. No repeated-learner inference.",
  viewport: [1440, 960],
  runs: [],
};
const save = () =>
  writeFileSync(dir + "/checks.json", JSON.stringify(report, null, 2) + "\n");
const compact = (s) => s.replace(/\s+/gu, "");
const button = (scope, name) =>
  scope.getByRole("button", { name, exact: true });
const rows = (p) => p.locator("[data-people] > li[data-review-item]");
const person = (p, name) =>
  rows(p).filter({ has: p.locator("summary").filter({ hasText: name }) });

async function sales({ p, index, prepare, click, read, check, focus, shot }) {
  const [buyer, key] = [
    ["平台架构师", "客服运营总监"],
    ["采购经理", "财务负责人"],
  ][index];
  const chapter = p.locator('[data-chapter="decision"]');
  await prepare(chapter, "客户推进全览");
  await click(chapter, "进入决策链");
  const entry = person(p, buyer);
  const from = entry.getByRole("button", { name: /^定位引荐人/ });
  await read(entry.locator("summary"), buyer);
  await read(from, key);
  await click(from, "打开引荐人");
  const contact = person(p, key);
  await focus(contact, "引荐人获得焦点");
  await read(contact.locator("summary"), key);
  await shot(contact);
  await click(button(contact, "返回引荐路径"), "返回引荐路径");
  await focus(from, "原引荐路径控件");
  check("联系人仍在本分区", await entry.isVisible());
}

async function bid({
  p,
  index,
  prepare,
  click,
  read,
  check,
  focus,
  shot,
  act,
}) {
  const panel = p.locator("[data-workflow=bidroom]");
  const lot = panel
    .locator("select")
    .filter({ has: p.locator("option", { hasText: "专项长标" }) });
  const option = lot.locator("option", { hasText: "专项长标" }).first();
  const list = panel.locator('[aria-label="标包条款"] button');
  await act("预置专项长标", async () => {
    await lot.selectOption(await option.getAttribute("value"));
    await list.nth(79).waitFor();
  });
  check("条款共 80 行", (await list.count()) === 80);
  const [n, subject] = [
    [68, "批量导入进度可见"],
    [72, "内网部署适配"],
  ][index];
  const query = panel.getByLabel("搜索条款", { exact: true });
  await prepare(query, "投标核对 · 专项长标");
  const term = "第 " + n + " 项";
  await act("搜索" + term, () => query.fill(term));
  const selected = list.filter({ hasText: term });
  await click(selected, "打开对应行");
  await focus(
    panel.getByRole("heading", { name: term, exact: true }),
    "当前条款标题",
  );
  const text = panel.locator("blockquote").filter({ hasText: subject });
  await read(text, subject);
  await read(text, "第 " + n + " 组验证记录");
  await shot(text);
  await click(button(panel, "返回条款"), "返回条款");
  await focus(selected, "原条款行");
  check(
    "行选中且检索保留",
    (await selected.getAttribute("aria-current")) === "true" &&
      (await query.inputValue()) === term,
  );
}

async function delivery({
  p,
  index,
  prepare,
  click,
  read,
  check,
  focus,
  shot,
}) {
  const [id, key, dept, answer] = [
    ["finance", "payment", "财务", "验收后 30 日内付款"],
    ["delivery", "acceptance", "交付", "50 路并发复测合格，客户服务中心签字"],
  ][index];
  const original = p.locator("[data-department=" + id + "] button");
  const field = p.locator("[data-term-field=" + key + "]");
  await prepare(original, "会签与履约 · 部门会签");
  await read(original, dept);
  await click(original, "定位" + dept + "核对项");
  await focus(field, "签发依据");
  await read(field.locator("dd"), answer);
  await shot(field);
  await click(button(field, "返回" + dept + "会签"), "返回" + dept + "会签");
  await focus(original, "原部门会签按钮");
  check("明细已收起", !(await field.isVisible()));
}

async function service({ p, index, prepare, click, read, check, focus, shot }) {
  const [key, title, answer] = [
    ["customer_tasks", "客户责任", "提供脱敏问题集及测试环境"],
    ["exclusions", "不含范围", "未含二期门店与外部系统改造"],
  ][index];
  const field = p.locator("[data-term-field=" + key + "]");
  const details = field.locator("xpath=ancestor::details[1]");
  const original = details.locator("summary").first();
  await prepare(original, "会签与履约 · 签发明细收起");
  await click(original, "查看付款条件、承诺及验收范围");
  await read(field.locator("dt"), title);
  await read(field.locator("dd"), answer);
  await shot(field);
  await click(button(details, "收起并返回核对项"), "收起并返回核对项");
  await focus(original, "原明细摘要");
  check("明细已收起", !(await field.isVisible()));
}

async function trial(browser, [role, user, task, tool], index) {
  const key = task.name + "-" + "AB"[index];
  const row = {
    key,
    role,
    user,
    ok: false,
    actions: [],
    checks: [],
    blockedWrites: 0,
    ms: null,
  };
  report.runs.push(row);
  let ctx,
    stage = "打开隔离账号",
    started = 0,
    omitted = 0;
  const duration = () => Math.round(performance.now() - started - omitted);
  try {
    const session = await open(browser, user, { tool });
    ctx = session.ctx;
    const { p, faults } = session;
    p.setDefaultTimeout(7500);
    await p.route("**/*", (r) => {
      if (["GET", "HEAD", "OPTIONS"].includes(r.request().method()))
        return r.fallback();
      row.blockedWrites++;
      return r.abort();
    });
    const check = (label, yes) => {
      stage = label;
      assert.ok(yes, label);
      row.checks.push(label);
    };
    const act = async (label, go) => {
      stage = label;
      const event = {
        label,
        atMs: started ? duration() : null,
        completed: false,
      };
      row.actions.push(event);
      await go();
      event.completed = true;
    };
    const prepare = async (node, name) => {
      stage = "准备" + name;
      await node.waitFor();
      row.start = name;
      started = performance.now();
    };
    const click = (node, label) => act(label, () => node.click());
    const focus = async (node, label) => {
      stage = "焦点 · " + label;
      await node.waitFor();
      await p.waitForFunction(
        (el) => document.activeElement === el,
        await node.elementHandle(),
        { timeout: 3500 },
      );
      check(stage, true);
    };
    const read = async (node, answer) => {
      stage = "核对可见原文 · " + answer;
      await node.waitFor();
      await node.scrollIntoViewIfNeeded();
      const text = await node.innerText();
      const visible = await node.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return (
          r.width > 0 &&
          r.height > 0 &&
          r.left >= 0 &&
          r.right <= innerWidth + 1 &&
          r.top >= 0 &&
          r.bottom <= innerHeight + 1 &&
          getComputedStyle(el).visibility === "visible"
        );
      });
      check(stage, visible && compact(text).includes(compact(answer)));
    };
    const shot = async (node) => {
      stage = "记录原画";
      const before = performance.now();
      await node.evaluate((el) =>
        el.scrollIntoView({ block: "center", behavior: "instant" }),
      );
      await p.evaluate(
        () =>
          new Promise((done) =>
            requestAnimationFrame(() => requestAnimationFrame(() => done())),
          ),
      );
      row.capture = key + ".png";
      await p.screenshot({ path: dir + "/" + row.capture });
      omitted += performance.now() - before;
    };
    await task({ p, prepare, read, click, check, focus, shot, act, index });
    row.ms = duration();
    check("无页面异常", faults.length === 0);
    check("未尝试写入", row.blockedWrites === 0);
    row.ok = true;
  } catch (e) {
    row.ms = started ? duration() : null;
    row.failedAt = stage;
    row.reason = e.name;
  } finally {
    await ctx?.close();
    save();
    console.log(key, row.ok ? "pass" : row.failedAt, row.reason ?? "", row.ms);
  }
}
const browser = await launch("chromium");
try {
  for (const spec of [
    ["销售", "admin", sales],
    ["售前", "editor", bid],
    ["交付", "delivery", delivery],
    ["服务", "service", service, "terms"],
  ]) {
    for (const index of [0, 1]) await trial(browser, spec, index);
  }
} finally {
  await browser.close();
}
assert.ok(
  report.runs.length === 8 && report.runs.every((r) => r.ok),
  "Role exercise regression",
);
