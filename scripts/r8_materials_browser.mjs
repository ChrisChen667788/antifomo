import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyMaterials({
  page,
  fixture,
  web,
  api,
  click,
  data,
  save,
}) {
  assert.equal(fixture.synthetic, true);
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  const result = {};
  async function open(actor, query) {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({
      ...query,
      space: fixture.space_id,
    }).toString();
    await page.goto(url.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, actor, fixture.password);
  }
  async function summary(text) {
    const element = await page.waitForFunction(
      (s) =>
        [...document.querySelectorAll("summary")].find(
          (n) => n.textContent === s && n.offsetHeight,
        ),
      {},
      text,
    );
    await element.asElement().click();
  }
  async function submit(label, path) {
    const [res] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.endsWith(path),
      ),
      click(label),
    ]);
    assert.ok(res.ok(), path + " " + res.status());
    return res.json();
  }
  async function fields(label, data) {
    await page.waitForFunction(
      (label, names) => {
        const section = document.querySelector(
          'section[aria-label="' + label + '"]',
        );
        return (
          section &&
          names.every((name) =>
            [...section.querySelectorAll("label")].some(
              (l) => l.firstElementChild?.textContent === name,
            ),
          )
        );
      },
      {},
      label,
      Object.keys(data),
    );
    await page.$eval(
      'section[aria-label="' + label + '"]',
      (node, values) => {
        for (const [name, value] of Object.entries(values)) {
          const field = [...node.querySelectorAll("label")]
            .find((l) => l.firstElementChild?.textContent === name)
            ?.querySelector("input,select");
          if (!field) throw new Error("No form field " + name);
          Object.getOwnPropertyDescriptor(
            Object.getPrototypeOf(field),
            "value",
          ).set.call(field, value);
          field.dispatchEvent(
            new Event(field.tagName === "SELECT" ? "change" : "input", {
              bubbles: true,
            }),
          );
        }
      },
      data,
    );
  }
  const file = async (name, content) => {
    await page.$eval(
      'section[aria-label="逐段核准资料"] input[type=file]',
      (input, [filename, body]) => {
        const dt = new DataTransfer();
        dt.items.add(new File([body], filename));
        input.files = dt.files;
        input.dispatchEvent(new Event("change", { bubbles: true }));
      },
      [name, content],
    );
    return submit("预览文件段落", "/material-preview");
  };

  await open("seller", { tab: "intelligence" });
  await click("来源与健康");
  await click("市公共资源交易公告（演练）", true);
  await summary("邮件与字幕取证");
  const mail = await file(
    "clarification.eml",
    "Subject: Procurement clarification\r\nFrom: staff@example.invalid\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n请核对采购期限\r\n\r\n另一段工作摘记",
  );
  assert.equal(mail.headers.Subject, "Procurement clarification");
  assert.equal(mail.segments.length, 2);
  const vtt = await file(
    "meeting.vtt",
    "WEBVTT\n\n00:01.000 --> 00:04.000\n本次未核备注\n\n00:05.000 --> 00:09.000\n客户要求复验接口",
  );
  assert.equal(vtt.segments[1].locator, "00:05.000 → 00:09.000");
  result["2.43.1"] = {
    mail_segments: mail.segments.length,
    vtt_segments: vtt.segments.length,
    cue: vtt.segments[1].locator,
  };
  await page.waitForFunction(() =>
    document.body.textContent.includes("客户要求复验接口"),
  );
  await page.click(
    'section[aria-label="逐段核准资料"] fieldset label:nth-of-type(2) input',
  );
  await fields("逐段核准资料", {
    归档标题: "会议授权片段",
    此份材料的授权出处网址: "https://tender.example/r8-meeting",
    选段授权依据: "隔离资料",
  });
  const first = await submit("核准并归档选段", "/material-import");
  const replay = await submit("核准并归档选段", "/material-import");
  assert.equal(first.captured, 1);
  assert.equal(replay.captured, 0);
  assert.equal(replay.revision_id, first.revision_id);
  await click("打开已归档原文");
  await click("展开全文与版本");
  await page.waitForFunction(() =>
    document
      .querySelector("dialog[open]")
      ?.innerText.includes("客户要求复验接口"),
  );
  const original = await page.$eval("dialog[open]", (n) => n.innerText);
  assert.ok(
    !original.includes("本次未核备注") && original.includes("00:05.000"),
  );
  result["2.43.2"] = {
    selected: replay.selected,
    duplicate_capture: replay.captured,
    unselected_absent: true,
    original_read: true,
  };
  await save("material-selected-original");
  await page.keyboard.press("Escape");

  await open("sa", {
    tab: "business",
    opportunityId: data.deal,
    tool: "review",
    section: "presales",
  });
  await summary("岗位建议任务");
  await fields("商机岗位建议", { 允许的工具步数: "1" });
  const limited = await submit("执行并预览建议", "/advice-runs");
  assert.equal(limited.data.steps.length, 1);
  assert.equal(limited.can_adopt, false);
  await fields("商机岗位建议", { 处置理由: "本轮需要条款依据" });
  const cancelled = await submit("取消本次建议", "/decision");
  assert.equal(cancelled.data.status, "cancelled");
  await fields("商机岗位建议", { 允许的工具步数: "2" });
  const full = await submit("执行并预览建议", "/advice-runs");
  assert.equal(full.data.steps.length, 2);
  assert.ok(full.quote);
  result["2.44.1"] = {
    tools: full.data.steps.map((s) => s.tool),
    one_step_blocked: !limited.can_adopt,
    external_cost_fen: full.data.external_cost_fen,
  };
  await page.waitForFunction(() =>
    document
      .querySelector('[aria-label="商机岗位建议"] blockquote')
      ?.textContent.includes("授权"),
  );
  await fields("商机岗位建议", {
    处置理由: "按原文约访核查",
    "本人跟进期限（北京时间）": "2030-01-14T10:30",
  });
  const adopted = await submit("本人采纳并登记跟进", "/decision");
  await page.waitForFunction(
    (id) =>
      document
        .querySelector('[aria-label="商机岗位建议"]')
        ?.textContent.includes(id),
    {},
    adopted.data.assignment_id,
  );
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "sa", password: fixture.password }),
  });
  const token = (await login.json()).access_token;
  const response = await fetch(
    api + "/api/commercial/opportunities/" + data.deal + "/assignments",
    { headers: { Authorization: "Bearer " + token } },
  );
  assert.equal(response.status, 200);
  const found = (await response.json()).items.filter(
    (t) =>
      t.id === adopted.data.assignment_id &&
      t.origin_key === "advice:" + full.id,
  );
  assert.equal(found.length, 1);
  result["2.44.2"] = {
    cancelled: cancelled.data.status,
    adopted: adopted.data.status,
    independently_read_assignments: found.length,
  };
  await save("advice-adopted");
  return result;
}
