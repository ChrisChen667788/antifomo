import assert from "node:assert/strict";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyRadar({
  page,
  fixture,
  web,
  api,
  click,
  data,
  save,
  downloaded,
  downloads,
}) {
  assert.equal(fixture.synthetic, true);
  const results = {};
  const loop = new URL("/commercial", web);
  const auth = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(auth.status, 200);
  const token = (await auth.json()).access_token;
  const seeded = await fetch(
    api + "/api/intelligence/sources/" + data.sourceId + "/imports",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({
        title: "华东地区智能制造采购更正公告",
        url: "https://tender.example/r8-change",
        body: "采购人：华东公共服务中心\n统一社会信用代码：91310000000000020X\n项目编号：YJ-630\n包号：02\n第02包技术要求：须提交智能制造接口联调计划。",
        authorization_ref: "隔离测试",
        idempotency_key: "r8-change",
      }),
    },
  );
  assert.ok(seeded.ok);
  const notice = (await seeded.json()).signals[0];
  async function route(params, user = "seller") {
    loop.search = new URLSearchParams({
      space: fixture.space_id,
      ...params,
    }).toString();
    await page.goto(loop.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, user, fixture.password);
  }
  async function set(label, value, findOption = false) {
    const control = await page.waitForFunction(
      (key) =>
        Array.from(document.querySelectorAll("label"))
          .find(
            (el) =>
              el.firstElementChild?.textContent === key &&
              el.getClientRects().length,
          )
          ?.querySelector("textarea,input,select"),
      {},
      label,
    );
    await control.asElement().evaluate(
      (el, [v, find]) => {
        const chosen = find
          ? [...el.options].find((o) => o.textContent.includes(v))?.value
          : v;
        if (chosen == null) throw Error("No matching option");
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
      [value, findOption],
    );
    await control.dispose();
  }
  async function checkDraftOnReturn(suffix, label, expected) {
    const second = await page.browserContext().newPage();
    try {
      await second.bringToFront();
      await page.waitForFunction(() => document.hidden);
      const checked = page.waitForResponse(
        (r) =>
          r.request().method() === "GET" &&
          new URL(r.url()).pathname.endsWith(suffix),
      );
      await page.bringToFront();
      assert.equal((await checked).status(), 200);
      await page.waitForFunction(
        (name, value) => {
          const control = [...document.querySelectorAll("label")]
            .find((l) => l.firstElementChild?.textContent === name)
            ?.querySelector("input,textarea,select");
          return control?.value === value;
        },
        {},
        label,
        expected,
      );
    } finally {
      await second.close();
    }
  }
  async function details(title) {
    const summary = await page.waitForFunction(
      (t) =>
        Array.from(document.querySelectorAll("summary")).find(
          (s) => s.textContent === t && s.getClientRects().length,
        ),
      {},
      title,
    );
    await summary.asElement().click();
    await summary.dispose();
  }
  const seen = (term) =>
    page.waitForFunction(
      (t) => document.querySelector("main")?.innerText.includes(t),
      {},
      term,
    );
  const post = async (text, suffix) => {
    const [r] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.endsWith(suffix),
      ),
      click(text),
    ]);
    assert.equal(r.status(), 200);
    return r.json();
  };
  await route({ tab: "intelligence" });
  await click("信号检索");
  await set("采购主体", "华东");
  await set("行业关键词", "智能制造");
  await set("地域关键词", "华东");
  await set("信号类别", "procurement");
  await click("应用检索条件");
  await seen("命中 1 条");
  await seen(notice.title);
  results["2.37.1"] = {
    authorized_hits: 1,
    filters: ["buyer", "region", "industry", "kind"],
  };
  await details("我的检索视图");
  await set("视图名称", "华东智能制造采购");
  const view = await post("保存当前检索条件", "/signal-search-views");
  assert.equal(view.data.filters.industry, "智能制造");
  await click("重置条件");
  await click("华东智能制造采购");
  await seen("命中 1 条");
  await save("radar-search");
  results["2.37.2"] = {
    personal_view: view.data.name,
    reapplied_hits: 1,
    revision: view.revision,
  };
  const project = (tool, section) => ({
    tab: "business",
    opportunityId: data.deal,
    section,
    tool,
  });
  await route(project("bid", "presales"), "sa");
  await details("本商机标包更正处置");
  await seen("适用于当前标包的义务 1 项");
  await click("02 包 · 技术要求", true);
  await seen("智能制造接口联调计划");
  results["2.38.1"] = {
    matched_lot: "02",
    matched_revision: notice.version,
    items: 1,
    obligation: "技术要求",
  };
  await set("处置结论", "adjusted");
  await set("处置依据或下一步", "售前将在技术响应中附联调排期");
  await checkDraftOnReturn(
    "/change-impacts",
    "处置依据或下一步",
    "售前将在技术响应中附联调排期",
  );
  const action = await post("登记本项处置", "/change-impacts");
  assert.equal(action.data.role, "sa");
  await seen("已登记 · 售前 · 已调整");
  await save("lot-impact");
  results["2.38.2"] = {
    role: action.data.role,
    revision: action.revision,
    disposition: action.data.disposition,
    draft_after_tab_return: true,
  };
  await route(project("library", "history"));
  await details("项目调研简报");
  await set("简报题目", "知识平台投标调研");
  await set("判断内容 1", "本包需要现场接口联调");
  await set("引用依据 1", "须提交智能制造接口联调计划", true);
  await click("增加判断");
  await set("判断内容 2", "现场设备型号仍需与采购方核对");
  await checkDraftOnReturn(
    "/research-brief",
    "判断内容 2",
    "现场设备型号仍需与采购方核对",
  );
  const draft = await post("保存简报草稿", "/research-brief");
  await seen("待复核 · 简报第 1 版");
  assert.equal(draft.brief.data.claims.length, 2);
  assert.equal(draft.brief.data.claims[0].revision_id, notice.revision_id);
  results["2.39.1"] = {
    claims: 2,
    with_citation: 1,
    unverified: 1,
    draft_after_tab_return: true,
  };
  await route(project("library", "history"), "sa");
  await details("项目调研简报");
  await set("简报复核意见", "已逐段核对，现场设备型号列待核");
  const approved = await post("通过简报复核", "/research-brief/review");
  assert.equal(approved.brief.data.status, "approved");
  await click("下载已复核版本");
  const body = (
    await downloaded(path.join(downloads, "项目调研简报.txt"))
  ).toString("utf8");
  assert.ok(
    body.includes(notice.url) &&
      body.includes("待核实　现场设备型号") &&
      body.includes("简报修订 2"),
  );
  await save("reviewed-research");
  results["2.39.2"] = {
    independent_reviewer: "sa",
    revision: 2,
    download: "txt",
    with_original_url: true,
    unknown_preserved: true,
  };
  return results;
}
