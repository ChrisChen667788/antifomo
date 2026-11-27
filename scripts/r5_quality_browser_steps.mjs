import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";

/** Real browser interactions for the authenticated quality tab of the isolated team fixture. */
export async function runQualityBrowserSteps(
  page,
  {
    opportunityTitle,
    evidenceQuote = "",
    caseLabel = "质量演练 " + randomUUID().slice(0, 8),
  },
) {
  const visibleButton = (name) =>
    [...document.querySelectorAll("button")].find(
      (el) =>
        !el.disabled &&
        el.getClientRects().length &&
        el.textContent.trim() === name,
    );
  async function click(name) {
    if (process.env.R5_BROWSER_TRACE === "1")
      console.log("Quality button", name);
    const node = await page.waitForFunction(visibleButton, {}, name);
    await node.asElement().click();
    await node.dispose();
  }
  async function open(summary) {
    const node = await page.waitForFunction(
      (text) =>
        [...document.querySelectorAll("summary")].find(
          (el) => el.textContent.trim() === text && el.getClientRects().length,
        ),
      {},
      summary,
    );
    if (!(await node.evaluate((el) => el.parentElement.open)))
      await node.asElement().click();
    await node.dispose();
  }
  async function field(button, label, value, byText = false) {
    if (process.env.R5_BROWSER_TRACE === "1")
      console.log("Quality field", label);
    const node = await page.waitForFunction(
      (submit, name) => {
        const form = [...document.querySelectorAll("form")].find((f) =>
          [...f.querySelectorAll("button")].some(
            (b) => b.textContent.trim() === submit,
          ),
        );
        return (
          form &&
          [...form.querySelectorAll("label")]
            .find((l) => l.firstChild?.textContent.trim() === name)
            ?.querySelector("input,textarea,select")
        );
      },
      {},
      button,
      label,
    );
    const el = node.asElement();
    if (await el.evaluate((n) => n.tagName === "SELECT")) {
      const option = byText
        ? await el.evaluate(
            (s, v) => [...s.options].find((o) => o.text === v)?.value,
            value,
          )
        : value;
      assert(option, "Choice missing " + label);
      await el.select(option);
    } else {
      await el.evaluate((n, v) => {
        const proto =
          n.tagName === "TEXTAREA"
            ? HTMLTextAreaElement.prototype
            : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value").set.call(n, v);
        n.dispatchEvent(new Event("input", { bubbles: true }));
      }, value);
    }
    await node.dispose();
  }
  function watch(method, suffix) {
    return page.waitForResponse(
      (r) =>
        r.request().method() === method &&
        new URL(r.url()).pathname.endsWith(suffix),
    );
  }
  async function save(button, suffix) {
    const [result] = await Promise.all([watch("POST", suffix), click(button)]);
    assert.equal(result.status(), 200, "Saving " + suffix);
    return result.json();
  }
  const [initial] = await Promise.all([
    watch("GET", "/quality"),
    click("质量与成本"),
  ]);
  const first = await initial.json();
  await page.waitForNetworkIdle();
  if (!first.policy) {
    await open("登记门槛与候选流程");
    await field("保存发布条件", "依据或回退原因", "隔离工程验收，先冻结条件");
    await save("保存发布条件", "/quality/policy");
  }
  await open("登记一条任务");
  const prepare = "登记样本";
  await field(prepare, "关联商机", opportunityTitle, true);
  for (const [label, value] of [
    ["岗位任务", "sales"],
    ["待完成的问题", caseLabel],
    ["原流程或工具", "手工查原文"],
    ["数据使用依据", "合成工作台演练"],
    ["难度", evidenceQuote ? "routine" : "insufficient"],
    ["样本来源", "synthetic"],
  ])
    await field(prepare, label, value);
  if (evidenceQuote)
    await field(prepare, "原文答案（无答案留空）", evidenceQuote);
  const sample = await save(prepare, "/quality/samples");
  await page.waitForNetworkIdle();
  await open("记录一次实际办理");
  function localTime(ms) {
    const date = new Date(ms);
    return new Date(ms - date.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16);
  }
  const before = Date.now();
  for (const [label, value] of [
    ["办理方式", "assisted"],
    ["开始时间", localTime(before - 180000)],
    ["结束时间", localTime(before - 120000)],
    ["结果", "completed"],
  ])
    await field("保存办理记录", label, value);
  await save("保存办理记录", "/observations");
  await page.waitForNetworkIdle();
  const loaded = watch("GET", "/quality");
  await click("刷新看板");
  const board = await (await loaded).json();
  const item = board.samples.find((s) => s.id === sample.id);
  assert.equal(item?.data.observations[0]?.duration_seconds, 60);
  const metric = (b) =>
    b.metrics.find(
      (m) =>
        m.role === "sales" &&
        m.workflow === "assisted" &&
        m.provenance === "synthetic",
    );
  const old = metric(first);
  const current = metric(board);
  assert.equal(current.denominator, (old?.denominator ?? 0) + 1);
  assert.equal(
    current.model_cost_minor.unknown,
    (old?.model_cost_minor.unknown ?? 0) + 1,
  );
  assert.equal(
    current.human_cost_minor.unknown,
    (old?.human_cost_minor.unknown ?? 0) + 1,
  );
  await page.waitForFunction(() => document.body.innerText.includes("60 秒"));
  return {
    registered: true,
    sample_created: true,
    observation_read_back: true,
    entered_synthetic_interval_seconds: 60,
    denominator: current.denominator,
    unknown_model_cost: current.model_cost_minor.unknown,
    unknown_human_cost: current.human_cost_minor.unknown,
  };
}
