// Invoked by r16_pipeline_ui.mjs --presales [--baseline]. No native mouse or real accounts.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";
import { promisify } from "node:util";

const archiveHash =
  "babb09464b18cf70ce030b0d05e9b97843b21b43fa1a2aa48687c1195ef15862";

export async function extractBaseline(root, webDir) {
  const input = path.join(
    root,
    "output/r16/Anti-FOMO-commercial-native-2.163.2.zip",
  );
  const bytes = await fs.readFile(input);
  assert.equal(createHash("sha256").update(bytes).digest("hex"), archiveHash);
  const local = path.join(webDir, "baseline.zip");
  await fs.writeFile(local, bytes, { flag: "wx", mode: 0o600 });
  await promisify(execFile)("unzip", ["-q", local, "src/*", "-d", webDir]);
}

export async function review({
  open,
  button,
  fill,
  focus,
  snap,
  post,
  fixture,
  data,
  report,
  baseline,
}) {
  report.comparison = {
    baseline_frontend_sha256: baseline ? archiveHash : null,
    synthetic: true,
    actions: [],
    writes: 0,
  };
  const stats = report.comparison;
  const page = await open("business", "owner", "responseBook");
  const api = "/response-book/" + data.second;
  const who = fixture.accounts.sa.user_id;
  const reason = "缺供应商授权页，请补交本包有效的授权原件";
  const due =
    new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10) + "T13:45";
  page.on("response", (r) => {
    if (
      r.request().method() === "POST" &&
      new URL(r.url()).pathname.endsWith(api)
    )
      stats.writes++;
  });
  // Both trials start with the same lot and exact subcriterion visible in the clause list.
  await fill(page, "响应标包", data.second);
  await page.waitForFunction(() =>
    document.body.innerText.includes("报告的供应商授权页"),
  );
  async function click(label, selector) {
    stats.actions.push(label);
    return button(page, label, selector);
  }
  async function value(label, v) {
    stats.actions.push(label);
    return fill(page, label, v);
  }
  async function submit(label) {
    stats.actions.push(label);
    return post(page, api, label);
  }
  if (baseline) {
    await click("证明与澄清");
    await value("核验子项", data.criterion);
    await value("满足度", "gap");
    await value("判断依据（内部）", reason);
    const gap = await submit("提交满足度判断");
    assert.equal(gap.criteria.at(-1).status, "gap");
    await click("指派或改派补证", "summary");
  } else {
    await click("缺材料，直接派工", "summary");
  }
  await value("补证负责人", who);
  await value("补证期限", due);
  await value(baseline ? "责任说明" : "所缺材料及要求", reason);
  if (!baseline) {
    await focus(page, 'textarea[name="reason"]');
    await snap(page, "dispatch", "登记缺口并派工");
    await page.setViewport({ width: 390, height: 844 });
    await focus(page, 'textarea[name="reason"]');
    await snap(page, "dispatch-mobile", "登记缺口并派工");
    await page.setViewport({ width: 1440, height: 990 });
  }
  const result = await submit(baseline ? "保存补证责任人" : "登记缺口并派工");
  const item = result.criteria.find((c) => c.id === data.criterion);
  assert.equal(item.assessment.note, reason);
  assert.equal(item.assignment.owner_id, who);
  assert.equal(item.assignment.reason, reason);
  assert.equal(
    item.assignment.due_at.slice(0, 16),
    new Date(due).toISOString().slice(0, 16),
  );
  assert.equal(result.package_key, "02");
  assert.equal(result.queue.length, 1);
  assert.equal(item.status, "gap");
  assert(!item.ready && !item.assessment.proof && !result.receipts.length);
  assert.equal(result.revision - data.revision, baseline ? 2 : 1);
  assert.equal(stats.writes, result.revision - data.revision);
  stats.equal_result = {
    lot: "02",
    one_gap: true,
    queued: true,
    owner_reason_due_verified: true,
    issued: false,
  };
  await button(page, "截标检查与签发");
  await page.waitForFunction(() =>
    document.body.innerText.includes("尚无满足证明"),
  );
  assert.equal(
    await page.evaluate(() =>
      document.body.innerText.includes("按当前正文指纹签发"),
    ),
    false,
  );
  if (baseline) return;
  const act = await page.waitForFunction(() =>
    [...document.querySelectorAll("li")]
      .find((el) =>
        el.innerText.startsWith("报告的供应商授权页 · 尚无满足证明"),
      )
      ?.querySelector("button"),
  );
  await act.asElement().focus();
  await page.keyboard.press("Enter");
  await page.waitForSelector('select[aria-label="核验子项"]');
  assert.equal(
    await page.$eval('select[aria-label="核验子项"]', (e) => e.value),
    data.criterion,
  );
  await focus(page, 'select[aria-label="核验子项"]');
  await snap(page, "proof", reason);
  await fill(page, "响应标包", data.bid);
  await page.waitForFunction(() =>
    document.body.innerText.includes("标包 01 · 2 条要求"),
  );
  await button(page, "截标检查与签发");
  const pane = '[aria-label="当前正文全文"]';
  const signArea = '[aria-label="本版签发检查"]';
  await page.waitForSelector(pane, { visible: true });
  const digest = await page.$eval(pane, (e) => e.textContent);
  const expected = createHash("sha256").update(digest).digest("hex");
  assert(
    await page.$eval(
      '[aria-label="本版签发检查"]',
      (e, h) => e.innerText.includes(h),
      expected,
    ),
  );
  await fill(page, "核读定位", "3");
  await page.waitForFunction(() =>
    document
      .querySelector('pre [data-current="true"]')
      ?.textContent.startsWith("## 引用目录"),
  );
  await button(page, "上一段");
  await focus(page, pane);
  await snap(page, "review", "技术条款第2项");
  await page.setViewport({ width: 390, height: 844 });
  await button(page, "下一段");
  await focus(page, pane);
  await snap(page, "review-mobile", "引用目录");
  assert(
    await page.$eval(pane, (e) => {
      const m = e.querySelector('[data-current="true"]');
      return (
        m.textContent.startsWith("## 引用目录") &&
        m.getBoundingClientRect().top < e.getBoundingClientRect().bottom
      );
    }),
  );
  await page.setViewport({ width: 1440, height: 990 });
  const consent = signArea + ' input[type="checkbox"]';
  await page.waitForSelector(consent, { visible: true });
  assert(
    await page.$eval(signArea, (area) =>
      [...area.querySelectorAll("button")].some(
        (el) => el.innerText.includes("按当前正文指纹签发") && el.disabled,
      ),
    ),
  );
  await page.focus(consent);
  await page.keyboard.press("Space");
  const signed = await post(
    page,
    "/response-book/" + data.bid,
    "按当前正文指纹签发",
  );
  assert.equal(signed.package_key, "01");
  assert.equal(signed.sha256, expected);
  assert.equal(signed.receipts.length, 2);
  assert.equal(signed.receipts.filter((r) => r.valid).length, 1);
  assert.equal(signed.receipts[0].valid, false);
  assert.equal(signed.receipts[1].sha256, expected);
  assert.equal(signed.receipts[1].file_layout, 2);
  assert.notEqual(signed.receipts[0].id, signed.receipts[1].id);
  assert.ok(signed.sections.every((s) => s.author !== signed.receipts[1].by));
  stats.signed_review = {
    lot: "01",
    prior_invalid: true,
    distinct_author: true,
    template_revision: 2,
  };
  await button(page, "核读 Word 与 PDF");
  await focus(page, '[aria-label="双格式核读"]');
  await snap(page, "publication", "业务签发编号");
  stats.exact_text_sha256_matches = true;
  stats.jump_to_correct_gap = true;
  stats.review_navigation = true;
}
