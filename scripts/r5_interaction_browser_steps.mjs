import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function runPocInteractionFaults({ browser, fixture, web, api }) {
  assert(
    fixture.synthetic &&
      [api, web].every((url) => new URL(url).hostname === "127.0.0.1"),
  );
  const errors = [];
  const target = fixture.local_poc;
  const endpoint = "/" + target.id + "/measurements";
  async function click(page, text, partial = false) {
    const handle = await page.waitForFunction(
      (text, partial) =>
        [...document.querySelectorAll("button")].find(
          (b) =>
            !b.disabled &&
            b.offsetHeight &&
            (partial
              ? b.textContent.includes(text)
              : b.textContent.trim() === text),
        ),
      {},
      text,
      partial,
    );
    await handle.asElement().click();
    await handle.dispose();
  }
  async function fillForm(page) {
    await click(page, "客户与商机");
    await click(page, fixture.opportunity_title, true);
    await click(page, "交付与服务移交");
    await click(page, "架构与 POC");
    const summary = await page.waitForFunction(
      (title) =>
        [...document.querySelectorAll("summary")].find((e) =>
          e.textContent.includes(title),
        ),
      {},
      target.title,
    );
    await summary.asElement().click();
    await summary.dispose();
    const edit = await page.waitForFunction(() =>
      [...document.querySelectorAll("summary")].find(
        (e) => e.textContent.trim() === "补录实测结果" && e.offsetHeight,
      ),
    );
    await edit.asElement().click();
    await edit.dispose();
    const form = await page.waitForFunction(() =>
      [...document.forms].find(
        (e) => e.offsetHeight && e.innerText.includes("本次实测值"),
      ),
    );
    const inputs = await form.asElement().$$("select,input");
    await inputs[0].select("0");
    await inputs[1].type(String(target.p95_ms));
    const value = await inputs[2].evaluate(
      (el, id) =>
        [...el.options].find((o) => o.value.endsWith(":" + id))?.value,
      target.span_id,
    );
    assert(value);
    await inputs[2].select(value);
    return value.split(":")[0];
  }
  async function openEditor() {
    const context = await browser.createBrowserContext();
    const page = await context.newPage();
    page.setDefaultTimeout(45000);
    await page.setViewport({ width: 1440, height: 980 });
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setRequestInterception(true);
    page.on("request", (r) => {
      const { origin, protocol } = new URL(r.url());
      void ([web, api].includes(origin) ||
      ["blob:", "data:", "about:"].includes(protocol)
        ? r.continue()
        : r.abort());
    });
    await page.goto(web + "/commercial", { waitUntil: "networkidle2" });
    await signInFromForm(page, fixture.username, fixture.password);
    return { page, signal: await fillForm(page) };
  }
  const first = await openEditor();
  const second = await openEditor();
  const send = async (page) => {
    const response = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith(endpoint),
    );
    await click(page, "保存实测并提交复核");
    return response;
  };
  // Drop exactly one response *after* the authenticated server has saved it.
  await first.page.evaluate((path) => {
    const realFetch = window.fetch.bind(window);
    let firstReply = true;
    window.fetch = async (url, init) => {
      const response = await realFetch(url, init);
      if (
        firstReply &&
        String(url).endsWith(path) &&
        init?.method === "POST" &&
        response.ok
      ) {
        firstReply = false;
        await response.clone().arrayBuffer();
        throw new TypeError("Network response lost after commit");
      }
      return response;
    };
  }, endpoint);
  const original = await send(first.page);
  assert.equal(original.status(), 200);
  const committed = await original.json();
  const originalBody = JSON.parse(original.request().postData());
  assert.equal(committed.revision, originalBody.expected_revision + 1);
  await first.page.waitForSelector('[role="alert"]', { visible: true });
  const retry = await send(first.page);
  assert.equal(retry.status(), 200);
  const replay = await retry.json();
  assert.equal(
    JSON.parse(retry.request().postData()).idempotency_key,
    originalBody.idempotency_key,
  );
  assert.equal(replay.id, committed.id);
  assert.equal(replay.revision, committed.revision);
  const stale = await send(second.page);
  assert.equal(stale.status(), 409);
  assert.notEqual(
    JSON.parse(stale.request().postData()).idempotency_key,
    originalBody.idempotency_key,
  );
  await second.page.waitForSelector('[role="alert"]', { visible: true });
  assert.equal(
    await second.page.evaluate(
      () =>
        [...document.forms]
          .find((f) => f.offsetHeight && f.innerText.includes("本次实测值"))
          .querySelector("input").value,
    ),
    String(target.p95_ms),
  );
  const auth = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert(auth.ok);
  const headers = {
    Authorization: "Bearer " + (await auth.json()).access_token,
    "Content-Type": "application/json",
  };
  try {
    const signal = await fetch(
      api + "/api/intelligence/signals/" + first.signal,
      { headers },
    ).then((r) => r.json());
    assert.equal(new URL(signal.url).hostname, "fixture.example");
    const sources = await fetch(
      api + "/api/intelligence/sources?space_id=" + signal.space_id,
      { headers },
    ).then((r) => r.json());
    const source = sources.find((s) => s.id === signal.source_id);
    assert(source);
    const secondTitle = "保留授权的独立数字化项目";
    async function create(path, data) {
      const response = await fetch(api + path, {
        method: "POST",
        headers,
        body: JSON.stringify(data),
      });
      assert(
        response.ok,
        "Could not prepare independent synthetic project " + path,
      );
      return response.json();
    }
    const independent = await create("/api/intelligence/sources", {
      space_id: fixture.space_id,
      entry_url: "https://separate.fixture.example/start",
      name: "独立来源",
      approved_domains: ["separate.fixture.example"],
      status: "active",
      idempotency_key: "separate-source",
      kind: "company",
      authorization_ref: "synthetic",
      collection_method: "authorized_import",
    });
    const notice = await create(
      "/api/intelligence/sources/" + independent.id + "/imports",
      {
        url: "https://separate.fixture.example/notice",
        title: secondTitle,
        body: "另一个主体计划改造内部审批流程。",
        authorization_ref: "synthetic",
        idempotency_key: "separate-doc",
      },
    );
    const separateSignal = notice.signals[0].id;
    const account = await create("/api/commercial/accounts", {
      space_id: fixture.space_id,
      name: "独立数字化主体",
      signal_ids: [separateSignal],
      idempotency_key: "separate-account",
    });
    const nextAction = "核对第二个项目的授权审批范围";
    const other = await create("/api/commercial/opportunities", {
      space_id: fixture.space_id,
      account_id: account.id,
      signal_id: separateSignal,
      owner_id: fixture.participants.delivery,
      title: secondTitle,
      next_action: nextAction,
      reason: "核查独立授权",
      idempotency_key: "separate-opportunity",
    });
    assert.notEqual(other.id, fixture.opportunity_id);
    const revoke = await fetch(api + "/api/intelligence/sources/" + source.id, {
      method: "PATCH",
      headers,
      body: JSON.stringify({
        ...source.config,
        expected_revision: source.revision,
        access_revoked: true,
      }),
    });
    assert(revoke.ok);
    const denied = await send(second.page);
    assert.equal(denied.status(), 403);
    assert.equal((await denied.json()).detail.code, "source_access_denied");
    await second.page.waitForFunction(
      (title, oldDeal, otherTitle) => {
        const text = document.body.innerText;
        return (
          text.includes("资料来源的阅读权限已变化") &&
          !text.includes(title) &&
          !text.includes(oldDeal) &&
          [...document.querySelectorAll("button")].some(
            (b) => b.offsetHeight && b.textContent.includes(otherTitle),
          )
        );
      },
      {},
      target.title,
      fixture.opportunity_title,
      secondTitle,
    );
    await click(second.page, secondTitle, true);
    await second.page.waitForFunction(
      (title) =>
        [...document.querySelectorAll("h2,h3")].some(
          (h) => h.textContent === title,
        ),
      {},
      secondTitle,
    );
    await second.page.waitForFunction(
      (note) => document.body.innerText.includes(note),
      {},
      nextAction,
    );
    await click(second.page, "今日工作");
    await click(second.page, "客户与商机");
    await click(second.page, secondTitle, true);
    assert(
      !(await second.page.evaluate(() => document.body.innerText)).includes(
        fixture.opportunity_title,
      ),
    );

    // Return to the separate editing session. Focus checks access again without a save.
    const resumed = first.page.waitForResponse(
      (r) =>
        r.request().method() === "GET" &&
        new URL(r.url()).pathname.endsWith(
          "/opportunities/" + fixture.opportunity_id,
        ) &&
        r.status() === 403,
    );
    await first.page.bringToFront();
    // Headless Chrome can keep both isolated contexts visible. Deliver the focus
    // notification explicitly and require the application to perform its real HTTP read.
    await first.page.evaluate(() => window.dispatchEvent(new Event("focus")));
    assert.equal(
      (await (await resumed).json()).detail.code,
      "source_access_denied",
    );
    await first.page.waitForFunction(
      (old, other) =>
        !document.body.innerText.includes(old) &&
        document.body.innerText.includes(other),
      {},
      target.title,
      secondTitle,
    );
    await second.page.bringToFront();
    const remove = await fetch(
      api +
        "/api/commercial/spaces/" +
        fixture.space_id +
        "/members/" +
        fixture.participants.delivery,
      { method: "DELETE", headers },
    );
    assert(remove.ok);
    const deniedRead = second.page.waitForResponse(
      (r) =>
        new URL(r.url()).pathname === "/api/commercial/accounts" &&
        r.request().method() === "GET" &&
        r.status() === 403,
    );
    await click(second.page, "刷新客户与商机");
    assert.equal(
      (await (await deniedRead).json()).detail.code,
      "commercial_space_access_denied",
    );
    await second.page.waitForFunction(
      (title) =>
        document.body.innerText.includes("空间内容已隐藏") &&
        !document.body.innerText.includes(title) &&
        !document.querySelector('nav[aria-label="商业工作台功能"]'),
      {},
      secondTitle,
    );
  } finally {
    await fetch(api + "/api/commercial/auth/logout", {
      method: "POST",
      headers,
    });
  }
  assert.deepEqual(errors, []);
  return {
    milestone: "2.18",
    surface: "交付与服务移交 / 架构与 POC / 补录实测结果",
    synthetic: true,
    isolated_browser_contexts: 2,
    lost_reply_at: "after_http_commit",
    lost_reply_visible_error: true,
    resend_status: 200,
    duplicate_request_same_key_and_revision: true,
    simultaneous_stale_editor_status: 409,
    stale_form_retained: true,
    revoked_source_status: 403,
    revoked_content_hidden: true,
    revoked_source_code: "source_access_denied",
    other_source_opportunity_opened: true,
    stale_project_absent_after_navigation: true,
    resumed_editor_rechecked_and_hid_revoked_project: true,
    removed_membership_code: "commercial_space_access_denied",
    removed_membership_hid_workspace: true,
    initial_revision: originalBody.expected_revision,
    final_revision: committed.revision,
    page_errors: errors.length,
  };
}
