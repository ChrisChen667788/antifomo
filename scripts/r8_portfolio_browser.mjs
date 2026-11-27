import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyPortfolio({
  page,
  fixture,
  web,
  api,
  click,
  data,
  save,
}) {
  const res = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(res.status, 200);
  const headers = {
    Authorization: "Bearer " + (await res.json()).access_token,
    "Content-Type": "application/json",
  };
  async function request(method, route, body) {
    const result = await fetch(api + route, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
    assert.ok(result.ok, method + " " + route + " " + result.status);
    return result.json();
  }
  const project = "/api/commercial/opportunities/" + data.deal;
  const source = await request("POST", project + "/citations", {
    field: "部署运行",
    disposition: "missing",
    reason: "边缘节点运行要求",
    owner_id: fixture.participants.sa,
    idempotency_key: "r8-portfolio-gap",
  });
  const url = new URL("/commercial", web);
  url.search = new URLSearchParams({
    tab: "portfolio",
    space: fixture.space_id,
  }).toString();
  const open = async () => {
    await page.goto(url.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, "seller", fixture.password);
  };
  await open();
  await click("边缘节点运行要求");
  const detail = 'section[aria-label="需求依据与取舍"]';
  const text = (selector, value) =>
    page.waitForFunction(
      (s, v) => document.querySelector(s)?.innerText.includes(v),
      {},
      selector,
      value,
    );
  await text(detail, data.title);
  const cells = await page.$$eval(
    'table[aria-label="需求影响"] tbody tr',
    (nodes) => {
      const row = nodes.find((r) => r.textContent.includes("边缘节点运行要求"));
      return [...row.cells].slice(1, 4).map((c) => Number(c.textContent));
    },
  );
  assert.deepEqual(cells, [1, 1, 1]);
  await save("product-demands");
  await page.$eval(detail + " form", (form) => {
    for (const [name, value] of Object.entries({
      choice: "schedule",
      reason: "先在隔离边缘节点验证可运维条件",
      review_on: "2031-03-02",
    })) {
      const input = form.elements.namedItem(name);
      Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(input),
        "value",
      ).set.call(input, value);
      input.dispatchEvent(
        new Event(input.tagName === "SELECT" ? "change" : "input", {
          bubbles: true,
        }),
      );
    }
  });
  const rechecked = page.waitForResponse(
    (response) =>
      response.request().method() === "GET" &&
      new URL(response.url()).pathname.endsWith("/portfolio/demands"),
  );
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  assert.equal((await rechecked).status(), 200);
  await page.waitForFunction(
    (s) => {
      const form = document.querySelector(s + " form");
      return (
        form?.elements.namedItem("reason")?.value ===
          "先在隔离边缘节点验证可运维条件" &&
        form.elements.namedItem("review_on")?.value === "2031-03-02"
      );
    },
    {},
    detail,
  );
  await click("登记产品取舍");
  await text(detail, "已登记纳入排期");
  await text(detail, "2031-03-02");
  await click("商机组合复盘");
  const board = 'section[aria-label="商机组合复盘"]';
  await text(board, "当前可读商机");
  await page.click(board + " details summary");
  await text(board, data.title);
  await click("留存本次商机基线");
  await text(board, "与基线比较");
  const saved = await page.$eval(board + " select", (s) => s.value);
  const original = await request("GET", project);
  await request("PATCH", project, {
    expected_revision: original.revision,
    deadline: "2001-02-03T09:00:00+08:00",
  });
  await open();
  await click("商机组合复盘");
  await page.waitForSelector(board + ' option[value="' + saved + '"]');
  await page.select(board + " select", saved);
  const diff = 'section[aria-label="基线差异"]';
  await text(diff, data.title);
  await text(diff, "2001/02/03".replaceAll("/", "-"));
  const live = await request(
    "GET",
    "/api/commercial/spaces/" +
      fixture.space_id +
      "/portfolio/checkpoints/" +
      saved,
  );
  const changed = live.items.find((x) => x.opportunity_id === data.deal);
  assert.equal(changed.change, "changed");
  assert.equal(changed.followup, "overdue");
  await save("pipeline-comparison");
  return {
    "2.45.1": {
      distinct_accounts: cells[0],
      projects: cells[1],
      occurrences: cells[2],
      citation_revision: source.revision,
    },
    "2.45.2": {
      decision: "schedule",
      rationale_read_back: true,
      unsaved_draft_survived_scope_recheck: true,
      next_review: "2031-03-02",
    },
    "2.46.1": {
      authorized_project_in_drill: true,
      business_day_timezone: "Asia/Shanghai",
    },
    "2.46.2": {
      restored_checkpoint: true,
      matched: live.counts.matched,
      verified_change: changed.followup,
    },
  };
}
