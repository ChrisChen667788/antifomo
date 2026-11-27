import assert from "node:assert/strict";
import fs from "node:fs/promises";
import {join} from "node:path";
import { seedUxCase } from "./r7_ux_fixture.mjs";
import { signInFromForm } from "./r5_browser_signin.mjs";

const tools = {
  plan: ["商机行动卡", "项目行动"],
  meetings: ["会前准备"],
  decision: ["基础投标决策单"],
  library: ["方案资料"],
  memory: ["上下文与已审阅经验", "经验记录与授权状态", "整理经验候选"],
  review: ["项目会审"],
  competitors: ["客户竞品异议"],
  bid: ["标包投标决策"],
  delivery: ["交付项目"],
  service: ["工单与回访"],
  fulfillment: ["履约与续约"],
};

export async function verifyAccess({ page, fixture, web, api, click, toolsOnly = false, seeded }) {
  assert.equal(fixture.synthetic, true);
  const data = seeded ?? await seedUxCase(api, fixture);
  const base = "/api/commercial/opportunities/" + data.deal;
  const paths = {
    plan: "playbooks",
    meetings: "meetings",
    decision: "bid-decision",
    library: "citations",
    review: "decision-reviews",
    competitors: "sales-development/objections",
    bid: "bid-qualification-decisions",
    delivery: "delivery-projects",
    service: "service-cases",
    fulfillment: "fulfillment",
  };
  const link = new URL("/commercial", web);
  link.search = new URLSearchParams({
    space: fixture.space_id,
    tab: "business",
    opportunityId: data.deal,
  }).toString();
  const log = {
    environment: "authenticated disposable loopback",
    role_access: {},
    practice: null,
  };
  await page.setViewport({ width: 1440, height: 900 });
  const shots=process.env.R7_BROWSER_SCREENSHOTS;
  async function capture(name, scrollTo){
    if(!shots) return;
    await fs.mkdir(shots,{recursive:true});
    if(scrollTo) await page.evaluate(text=>{
      const element=[...document.querySelectorAll("main h2,main h3,main summary,main p")].find(n=>n.textContent.includes(text) && n.getClientRects().length);
      element?.scrollIntoView({block:"start"});
    },scrollTo);
    await page.screenshot({path:join(shots,name+".png")});
  }
  async function tap(selector) {
    const handle = await page.waitForSelector(selector, { visible: true });
    await handle.click();
    await handle.dispose();
  }
  async function afterPost(suffix, action) {
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.endsWith(suffix),
      ),
      action(),
    ]);
    assert.equal(response.status(), 200, suffix + " " + response.status());
    return {
      body: await response.json(),
      command: JSON.parse(response.request().postData()),
    };
  }
  for (const user of ["seller", "delivery", "service", "sa"]) {
    await page.goto(link.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, user, fixture.password);
    await page.waitForFunction(
      (title) => document.querySelector("main h1")?.textContent === title,
      {},
      data.title,
    );
    log.role_access[user] = [];
    for (const [key, titles] of Object.entries(tools)) {
      if (process.env.R5_BROWSER_TRACE === "1")
        console.log("Read as", user, key);
      await tap(".cu-project-index summary");
      const [read] = await Promise.all([
        page.waitForResponse((response) => {
          if (response.request().method() !== "GET") return false;
          const url = new URL(response.url());
          if (url.origin !== api) return false;
          return key === "memory"
            ? url.pathname ===
                "/api/commercial/spaces/" + fixture.space_id + "/memories" &&
                url.searchParams.get("project_id") === data.deal
            : url.pathname === base + "/" + paths[key];
        }),
        tap('[data-return-focus="index-' + key + '"]'),
      ]);
      assert.equal(read.status(), 200, user + " " + key + " scoped read");
      const match = await page.waitForFunction(
        (tool, titles, deal) => {
          const params = new URL(location.href).searchParams;
          if (
            params.get("tool") !== tool ||
            params.get("opportunityId") !== deal
          )
            return false;
          return Array.from(
            document.querySelectorAll("main h2, main h3, main h4"),
          ).find(
            (n) =>
              titles.includes(n.textContent.trim()) &&
              n.getClientRects().length,
          )?.textContent;
        },
        {},
        key,
        titles,
        data.deal,
      );
      log.role_access[user].push({
        tool: key,
        status: read.status(),
        read: await match.jsonValue(),
      });
      await match.dispose();
    }
    if(!toolsOnly && user==="seller" && shots){
      await tap('[data-return-focus="group-overview"]');
      await tap('[data-return-focus="blocker-'+data.lots[1].bid+'"]');
      await click("用这条要求准备首访");
      await page.waitForFunction(()=>document.querySelector('[aria-label="本次首访的依据"]')?.innerText.includes("供应商授权书"));
      await page.waitForFunction(()=>Array.from(document.querySelectorAll("label")).some(l=>l.textContent.includes("采购方认可谁出具授权书") && l.querySelector("textarea")));
      await capture("sales-first-visit","新人演练");
    }
  }
  if (toolsOnly) return log.role_access;
  // The SA follows the same link a sales colleague can send after inspecting package 02.
  await tap('[data-return-focus="group-overview"]');
  await tap('[data-return-focus="blocker-' + data.lots[1].bid + '"]');
  await click("用这条要求准备首访");
  const guide = await page.waitForFunction(
    (lot) =>
      document
        .querySelector('[aria-label="本次首访的依据"]')
        ?.textContent.includes(lot),
    {},
    data.lots[1].clause,
  );
  await guide.dispose();
  await page.waitForFunction(() =>
    [...document.querySelectorAll("label")].some(
      (l) =>
        l.textContent.includes("如何核对授权书的签发主体、被授权主体和签章") &&
        l.querySelector("textarea"),
    ),
  );
  await capture("presales-first-visit","新人演练");
  const first = await afterPost("/coaching", () => click("检查演练遗漏"));
  const pin = first.body.data.bid_context_ref;
  assert.deepEqual([pin.id, pin.row_id], [data.lots[1].bid, data.lots[1].row]);
  assert.equal(first.body.data.role, "sa");
  const questions=first.body.data.targets.map(t=>t.question).join(" ");
  for(const required of ["签发主体","产品型号","有效期","签章页","留存"])assert.ok(questions.includes(required));
  assert.ok(!/数据|接口/.test(questions));
  assert.equal(first.body.data.gaps.length, 3);
  const gapSummary = await page.waitForFunction(() =>
    [...document.querySelectorAll("summary")].find(
      (e) =>
        e.getClientRects().length && e.textContent.includes("3 个待补问题"),
    ),
  );
  await gapSummary.asElement().click();
  await gapSummary.dispose();
  const next = "向采购经办人核实第02包授权书的签章口径";
  await page.waitForFunction(() =>
    [...document.querySelectorAll("form")].some((f) =>
      f.innerText.includes("保存复盘并分派待办"),
    ),
  );
  await page.evaluate(
    (action, owner) => {
      const form = [...document.querySelectorAll("form")].find((f) =>
        f.innerText.includes("保存复盘并分派待办"),
      );
      for (const label of form.querySelectorAll("label")) {
        const element = label.querySelector("input,textarea,select");
        if (!element) continue;
        let value;
        if (label.textContent.includes("本次漏问"))
          value = [...element.options].find((o) => o.value)?.value;
        else if (label.textContent.includes("当时漏问"))
          value = "未问清签章人和适用范围";
        else if (label.textContent.includes("下次向谁")) value = action;
        else if (label.textContent.includes("责任人")) value = owner;
        else if (label.textContent.includes("期限")) value = "2030-01-15T10:00";
        else continue;
        const select = element instanceof HTMLSelectElement;
        Object.getOwnPropertyDescriptor(
          Object.getPrototypeOf(element),
          "value",
        ).set.call(element, value);
        element.dispatchEvent(
          new Event(select ? "change" : "input", { bubbles: true }),
        );
      }
    },
    next,
    fixture.participants.sa,
  );
  const path =
    base + "/sales-development/coaching/" + first.body.id + "/debrief";
  const debrief = await afterPost("/debrief", () =>
    click("保存复盘并分派待办"),
  );
  const note = debrief.body.data.debriefs[0];
  assert.equal(note.owner_id, fixture.participants.sa);
  assert.ok(note.assignment_id);
  await page.waitForFunction(
    (action) => document.body.innerText.includes("跟进 · " + action),
    {},
    next,
  );
  await capture("presales-action","3 个待补问题");
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "sa", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const auth = {
    Authorization: "Bearer " + (await login.json()).access_token,
    "Content-Type": "application/json",
  };
  const replay = await fetch(api + path, {
    method: "POST",
    headers: auth,
    body: JSON.stringify(debrief.command),
  });
  assert.equal(replay.status, 200);
  assert.equal(
    (await replay.json()).data.debriefs[0].assignment_id,
    note.assignment_id,
  );
  const assignments = await fetch(api + base + "/assignments", {
    headers: auth,
  });
  assert.equal(assignments.status, 200);
  const matches = (await assignments.json()).items.filter(
    (a) => a.title === next,
  );
  assert.equal(matches.length, 1);
  assert.equal(matches[0].id, note.assignment_id);
  assert.equal(matches[0].owner_id, fixture.participants.sa);
  log.practice = {
    package: "02",
    role: "sa",
    pinned_clause: true,
    gaps: 3,
    debrief_and_assignment_readback: true,
    same_command_replay: true,
    matching_assignments: matches.length,
  };
  return log;
}
