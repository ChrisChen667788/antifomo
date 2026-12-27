import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyIntake({
  page,
  fixture,
  web,
  api,
  click,
  data,
  save,
}) {
  assert.equal(fixture.synthetic, true);
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.ok(login.ok);
  const token = (await login.json()).access_token;
  async function seed(title, slug, body) {
    const response = await fetch(
      api + "/api/intelligence/sources/" + data.sourceId + "/imports",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + token,
        },
        body: JSON.stringify({
          title,
          url: "https://tender.example/" + slug,
          body:
            "采购人：华东公共服务中心\n统一社会信用代码：91310000000000020X\n项目编号：YJ-630\n包号：02\n" +
            body,
          authorization_ref: "隔离演练",
          idempotency_key: slug,
        }),
      },
    );
    assert.ok(response.ok, await response.clone().text());
    return (await response.json()).signals[0];
  }
  async function route(params, user = "seller") {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({
      space: fixture.space_id,
      ...params,
    }).toString();
    await page.goto(url.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, user, fixture.password);
  }
  const project = (tool, section) => ({
    tab: "business",
    opportunityId: data.deal,
    section,
    tool,
  });
  async function details(title) {
    const element = await page.waitForFunction(
      (t) =>
        [...document.querySelectorAll("summary")].find(
          (el) => el.textContent === t && el.getClientRects().length,
        ),
      {},
      title,
    );
    await element.asElement().click();
    await element.dispose();
  }
  async function set(label, value, match = false) {
    const e = await page.waitForFunction(
      (l) =>
        [...document.querySelectorAll("label")]
          .find(
            (el) =>
              el.firstElementChild?.textContent === l &&
              el.getClientRects().length,
          )
          ?.querySelector("input,textarea,select"),
      {},
      label,
    );
    await e.asElement().evaluate(
      (el, [value, match]) => {
        const chosen = match
          ? [...el.options].find((o) => o.textContent.includes(value))?.value
          : value;
        if (chosen == null) throw Error("Missing option");
        Object.getOwnPropertyDescriptor(
          Object.getPrototypeOf(el),
          "value",
        ).set.call(el, chosen);
        el.dispatchEvent(
          new Event(el.tagName === "SELECT" ? "change" : "input", {
            bubbles: true,
          }),
        );
      },
      [value, match],
    );
    await e.dispose();
  }
  const seen = (term) =>
    page.waitForFunction(
      (t) => document.querySelector("main")?.innerText.includes(t),
      {},
      term,
    );
  async function result(method, suffix, action) {
    const [r] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === method &&
          new URL(r.url()).pathname.endsWith(suffix),
      ),
      action(),
    ]);
    assert.equal(r.status(), 200, await r.text());
    return r.json();
  }
  await seed(
    "接口核验采购说明",
    "r9-intake-original",
    "请供应商核实现场接口。",
  );
  await route({ tab: "intelligence" });
  await click("信号检索");
  await set("行业关键词", "接口核验");
  await details("我的检索视图");
  await set("视图名称", "接口核验跟踪");
  await result("POST", "/signal-search-views", () => click("保存当前检索条件"));
  await click("查看新增命中");
  await seen("首次确认后开始跟踪");
  const base = await result("POST", "/changes", () => click("建立已看基线"));
  assert.equal(base.matched, 1);
  assert.equal(base.initialized, true);
  const results = {
    "2.47.1": { personal_baseline: base.revision, matched: base.matched },
  };
  const notice = await seed(
    "接口核验采购更正公告",
    "r9-intake-correction",
    "第02包技术要求：交付接口验收清单。",
  );
  await result("GET", "/changes", () => click("重新检查命中"));
  await seen("本次有 1 条新增或修订");
  await save("view-changes");
  const confirmed = await result("POST", "/changes", () =>
    click("确认本次已看"),
  );
  assert.equal(confirmed.items.length, 0);
  assert.equal(confirmed.matched, 2);
  results["2.47.2"] = {
    added: 1,
    remaining_unread: 0,
    revision: confirmed.revision,
  };
  await route(project("bid", "presales"), "sa");
  await details("本商机标包更正处置");
  const groups = await result("GET", "/packages", () =>
    details("各标包处置与任务"),
  );
  const lot = groups.packages.find((g) => g.package === "02");
  const item = lot.items.find((r) => r.signal_id === notice.id);
  assert.equal(item.status, "open");
  assert.ok(groups.packages.find((g) => g.package === "01"));
  results["2.48.1"] = {
    packages: groups.packages.length,
    open: lot.open,
    scope: item.package,
  };
  await click("分派本项落实任务");
  await set("落实负责人", fixture.participants.sales);
  await set("落实截止日期", "2030-12-10");
  await set("落实任务内容", "售前与交付核实本包接口验收清单");
  const assignment = await result("POST", "/assign", () =>
    click("创建落实任务"),
  );
  assert.ok(assignment.data.assignment_id);
  await seen("落实任务 · 售前与交付核实本包接口验收清单");
  await save("package-followup");
  results["2.48.2"] = {
    package: lot.package,
    assigned: true,
    due_on: "2030-12-10",
  };
  await route(project("library", "history"));
  await details("项目调研简报");
  await set("简报题目", "采购接口验收调研");
  await set("判断内容 1", "采购方已发技术更正");
  await set("引用依据 1", "第02包技术要求：交付接口验收清单", true);
  await click("增加判断");
  await set("判断内容 2", "验收清单需要由交付准备");
  await result("POST", "/research-brief", () => click("保存简报草稿"));
  await route(project("library", "history"), "sa");
  await details("项目调研简报");
  await set("简报复核意见", "验收清单待补充来源");
  await result("POST", "/review", () => click("通过简报复核"));
  await route(project("library", "history"));
  await details("项目调研简报");
  await set("待核判断", "2");
  await set("补证原文段落", "第02包技术要求：交付接口验收清单", true);
  const updated = await result("POST", "/supplement", () =>
    click("提交补证并重新送审"),
  );
  assert.equal(updated.brief.data.status, "draft");
  assert.equal(updated.brief.data.claims[1].signal_id, notice.id);
  results["2.49.1"] = {
    amended_claim: 2,
    revision: updated.revision,
    review_state: "draft",
  };
  await details("比较简报修订");
  const diff = await result("GET", "/compare", () => click("查看判断差异"));
  assert.equal(diff.items.length, 1);
  assert.equal(diff.items[0].change, "supplemented");
  assert.equal(diff.items[0].after.source.url, notice.url);
  assert.ok(Date.parse(diff.items[0].after.source.fetched_at));
  await seen("1 条判断有变化");
  await seen("采集于");
  await save("brief-revisions");
  results["2.49.2"] = {
    from: diff.from_revision,
    to: diff.to_revision,
    changes: 1,
    source_paragraph: diff.items[0].after.source.paragraph,
    capture_date_visible: true,
  };
  return results;
}
