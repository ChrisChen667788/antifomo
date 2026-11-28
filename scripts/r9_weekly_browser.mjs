import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

// A returned stakeholder verification becomes the same assignee's actionable project record.
export async function verifyWeekly({
  page,
  fixture,
  web,
  api,
  data,
  click,
  save,
}) {
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const headers = {
    "Content-Type": "application/json",
    Authorization: "Bearer " + (await login.json()).access_token,
  };
  async function request(method, path, body) {
    const response = await fetch(
      api + (path.startsWith("/api/") ? path : "/api/commercial/" + path),
      {
        method,
        headers,
        body: body && JSON.stringify(body),
      },
    );
    assert.ok(response.ok, method + " " + path + " " + response.status);
    return response.json();
  }
  const notice = await request(
    "POST",
    "/api/intelligence/sources/" + data.sourceId + "/imports",
    {
      title: "政企数据平台技术评审排期",
      url: "https://tender.example/weekly-review",
      body: "采购人：技术服务中心\n项目编号：ZW-056\n本周需核实技术评审接口人。",
      authorization_ref: "隔离演练",
      idempotency_key: "weekly-notice",
    },
  );
  const signal = notice.signals[0].id;
  const account = await request("POST", "accounts", {
    space_id: fixture.space_id,
    name: "技术服务中心（演练）",
    signal_ids: [signal],
    idempotency_key: "weekly-account",
  });
  const project = await request("POST", "opportunities", {
    title: "政企知识检索项目 · 周会演练",
    space_id: fixture.space_id,
    account_id: account.id,
    signal_id: signal,
    owner_id: fixture.participants.sales,
    next_action: "核实技术评审人",
    reason: "本周有评审",
    idempotency_key: "weekly-project",
  });
  assert.notEqual(project.id, data.deal);
  const path = "opportunities/" + project.id;
  const followup = await request("POST", path + "/deal-review/stakeholders", {
    action: "followup",
    expected_revision: 0,
    idempotency_key: "weekly-role-gap",
    role: "technical",
    owner_id: fixture.participants.sales,
    due_at: new Date(Date.now() + 86400000).toISOString(),
    next_step: "约见信息中心技术负责人",
  });
  const id = followup.data.assignment_id;
  const returned = await request("PATCH", "assignments/" + id, {
    action: "return",
    expected_revision: 1,
    idempotency_key: "weekly-return",
    reason: "需要售前接手",
  });
  assert.equal(returned.status, "returned");
  const url = new URL("/commercial", web);
  url.search = new URLSearchParams({
    tab: "portfolio",
    space: fixture.space_id,
  }).toString();
  await page.goto(url.href, { waitUntil: "networkidle2" });
  await signInFromForm(page, "seller", fixture.password);
  await click("周会协调");
  await click(returned.title);
  const detail = 'section[aria-label="行动协调详情"]';
  const table = 'table[aria-label="周会行动清单"]';
  const rowText = (value) =>
    page.waitForFunction(
      (s, title, text) =>
        [...document.querySelectorAll(s + " tbody tr")].some(
          (row) =>
            row.innerText.includes(title) && row.innerText.includes(text),
        ),
      {},
      table,
      returned.title,
      value,
    );
  await rowText("已退回");
  await save("weekly-triage");
  const reason = "售前在技术评审前核实接口和采购验收责任人";
  const date = new Date(Date.now() + 6 * 86400000).toISOString().slice(0, 10);
  const fields = {
    assignee_id: fixture.participants.sa,
    follow_up_on: date,
    reason,
  };
  await page.$eval(
    detail + " form",
    (form, fields) => {
      for (const [name, value] of Object.entries(fields)) {
        const control = form.elements.namedItem(name);
        Object.getOwnPropertyDescriptor(
          Object.getPrototypeOf(control),
          "value",
        ).set.call(control, value);
        control.dispatchEvent(
          new Event(control.tagName === "SELECT" ? "change" : "input", {
            bubbles: true,
          }),
        );
      }
    },
    fields,
  );
  await click("确认分派并加入待办");
  await rowText("已协调");
  await rowText(date);
  await page.waitForFunction(
    (sel, reason) => document.querySelector(sel)?.innerText.includes(reason),
    {},
    detail,
    reason,
  );
  await click("打开项目行动");
  const article = await page.waitForFunction(
    (title, note) =>
      [...document.querySelectorAll("article")].find(
        (a) =>
          a.querySelector("h3")?.textContent === title &&
          a.textContent.includes(note),
      ),
    {},
    returned.title,
    reason,
  );
  await article.dispose();
  const assigneeUrl = new URL("/commercial", web);
  assigneeUrl.search = new URLSearchParams({
    space: fixture.space_id,
    tab: "business",
    opportunityId: project.id,
    section: "overview",
    tool: "plan",
    assignmentId: id,
  }).toString();
  await page.goto(assigneeUrl.href, { waitUntil: "networkidle2" });
  await signInFromForm(page, "sa", fixture.password);
  const target = await page.waitForFunction(
    (title, note) =>
      [...document.querySelectorAll("article")].find(
        (a) =>
          a.querySelector("h3")?.textContent === title &&
          a.innerText.includes(note),
      ),
    {},
    returned.title,
    reason,
  );
  const finish = await target
    .asElement()
    .evaluateHandle((a) =>
      [...a.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === "完成任务",
      ),
    );
  const updated = page.waitForResponse(
    (r) =>
      r.request().method() === "PATCH" &&
      r.url().endsWith("/assignments/" + id),
  );
  await finish.asElement().click();
  await finish.dispose();
  await target.dispose();
  const result = await updated;
  assert.ok(result.ok());
  const saved = await result.json();
  assert.equal(saved.status, "completed");
  assert.equal(saved.owner_id, fixture.participants.sa);
  const listing = await request(
    "GET",
    "spaces/" + fixture.space_id + "/portfolio/weekly",
  );
  const after = listing.items.find((row) => row.id === id);
  assert.equal(after.revision, 4);
  assert.equal(after.decision, reason);
  assert.equal(after.blocker, null);
  assert.equal(after.status, "completed");
  return {
    "2.56.1": {
      upstream: "2.50 stakeholder follow-up",
      blocker: "returned",
      project_drilldown: true,
    },
    "2.56.2": {
      rescheduled: true,
      recipient: "sa",
      completed_via_project: true,
      revision: after.revision,
      management_readback: "completed",
    },
  };
}
