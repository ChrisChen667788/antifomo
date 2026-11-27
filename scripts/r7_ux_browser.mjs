import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { seedUxCase } from "./r7_ux_fixture.mjs";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyUx({ page, fixture, web, api, click }) {
  const data = await seedUxCase(api, fixture);
  const archive = process.argv.includes("--archived"),
    folder = process.env.R7_BROWSER_SCREENSHOTS;
  if (folder) await fs.mkdir(folder, { recursive: true });
  const save = async (name) => {
    if (folder)
      await page.screenshot({ path: path.join(folder, name + ".png") });
  };
  async function waitText(t) {
    try {
      await page.waitForFunction(
        (text) => document.querySelector("main")?.innerText.includes(text),
        {},
        t,
      );
    } catch (error) {
      await save("failed-reading");
      console.error(
        "Missing",
        t,
        await page.evaluate(() => ({
          route: location.search,
          headings: [...document.querySelectorAll("main h2,main h3")]
            .map((x) => x.textContent)
            .slice(0, 20),
          expanded: [...document.querySelectorAll("main [aria-expanded]")]
            .map((x) => [x.textContent, x.getAttribute("aria-expanded")])
            .slice(0, 18),
          status: [...document.querySelectorAll("main [role=status]")].map(
            (x) => x.textContent,
          ),
        })),
      );
      throw error;
    }
  }
  const tap = async (selector) => {
    const node = await page.waitForSelector(selector, { visible: true });
    await node.click();
    await node.dispose();
  };
  const focusKey = (key) => '[data-return-focus="' + key + '"]';
  const group = ".cu-list-tabs button:nth-child(2)";
  await page.setViewport({ width: 1440, height: 900 });
  await signInFromForm(page, "seller", fixture.password);
  await tap(group);
  await page.waitForFunction(
    (title) =>
      [...document.querySelectorAll(".cu-task-title")].some(
        (b) => b.textContent === title,
      ),
    {},
    data.title,
  );
  await save("today");
  const sample = {
    environment: "loopback authenticated disposable rehearsal",
    version: archive ? "2.36" : "2.36.1",
    journeys: [],
    viewport_checks: [],
  };
  if (archive) {
    for (let i = 0; i < 3; i++) {
      await click(data.title);
      await click("政策与投标响应");
      await waitText("核查标包");
      const field = await page.waitForSelector(
        'select:has(option[value="' + data.lots[1].bid + '"])',
      );
      await field.select(data.lots[1].bid);
      await waitText(data.lots[1].clause);
      sample.journeys.push({
        target: "02",
        activations_to_qualification: 3,
        clause_reader: false,
      });
      if (i === 0) await save("lot-before");
      await click("今日工作");
      await tap(group);
    }
  } else {
    const widths = [
      [1440, 900, "light"],
      [1280, 800, "dark"],
      [390, 844, "light"],
    ];
    for (const [width, height, theme] of widths) {
      await page.setViewport({ width, height });
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
      ]);
      await tap(focusKey("open-" + data.deal));
      await waitText(data.title);
      const blocker = focusKey("blocker-" + data.lots[1].bid);
      await page.waitForFunction(() =>
        document.querySelector(".cu-project")?.textContent.includes("已终止"),
      );
      await page.waitForSelector(blocker, { visible: true });
      const metrics = await page.evaluate(
        (sel) => ({
          width: innerWidth,
          scroll_width: document.documentElement.scrollWidth,
          heading_y: document.querySelector("main h1").getBoundingClientRect()
            .top,
          action_y: document.querySelector(sel).getBoundingClientRect().top,
        }),
        blocker,
      );
      assert.ok(metrics.scroll_width <= width + 1, JSON.stringify(metrics));
      if (width > 800)
        assert.ok(
          metrics.action_y < height,
          "critical action below fold " + JSON.stringify(metrics),
        );
      sample.viewport_checks.push({ ...metrics, height, theme });
      await save("opportunity-" + width + "-" + theme);
      if (width === 390) {
        const mobileLots = [];
        for (const [i, lot] of data.lots.entries()) {
          const button = await page.waitForSelector(
            focusKey("lot-" + lot.bid),
            { visible: true },
          );
          const box = await button.evaluate((node) => {
            node.scrollIntoView({ block: "center", inline: "nearest" });
            const rect = node.getBoundingClientRect(),
              wrapper = node.closest(".cu-project-table-wrap");
            return {
              left: rect.left,
              right: rect.right,
              height: rect.height,
              table_width: wrapper.scrollWidth,
              table_viewport: wrapper.clientWidth,
            };
          });
          assert.ok(
            box.left >= 0 && box.right <= width + 1 && box.height >= 44,
            JSON.stringify(box),
          );
          await button.click();
          await button.dispose();
          const state = await page.waitForFunction(
            (clause) => {
              const selected = document.querySelector(
                '[aria-label="各标包核查状态"] button[aria-pressed="true"]',
              );
              return selected &&
                document.querySelector("main")?.innerText.includes(clause)
                ? selected.innerText
                : false;
            },
            {},
            lot.clause,
          );
          assert.ok((await state.jsonValue()).includes(lot.key));
          const current = new URL(page.url()).searchParams;
          assert.equal(current.get("bidId"), lot.bid);
          assert.equal(current.get("rowId"), i === 0 ? null : lot.row);
          await page.goBack();
          await page.waitForFunction(
            (key) => document.activeElement?.dataset.returnFocus === key,
            {},
            "lot-" + lot.bid,
          );
          mobileLots.push({ package: lot.key, ...box });
        }
        sample.mobile_lot_actions = mobileLots;
      }
      const start = performance.now();
      await tap(blocker);
      const reader = await page.waitForFunction(() =>
        [...document.querySelectorAll("button")].find(
          (b) =>
            b.textContent.trim() === "核对条款原文" &&
            b.getClientRects().length,
        ),
      );
      assert.equal(
        new URL(page.url()).searchParams.get("bidId"),
        data.lots[1].bid,
      );
      await reader
        .asElement()
        .evaluate((node) => node.scrollIntoView({ block: "center" }));
      const requestRead = page.waitForResponse(
        (response) =>
          response.request().method() === "GET" &&
          new URL(response.url()).pathname.endsWith("/revisions"),
      );
      const readStart = performance.now();
      if (width === 1280) {
        await reader.asElement().focus();
        await page.keyboard.press("Enter");
      } else await reader.asElement().click();
      await waitText("展开全文与版本");
      const shortRender = performance.now() - readStart;
      const timing = (await requestRead).timing();
      const fullStart = performance.now();
      await click("展开全文与版本");
      await page.waitForSelector("dialog[open]");
      await page.waitForFunction(
        (clause) =>
          document.querySelector("dialog[open]")?.innerText.includes(clause),
        {},
        data.lots[1].clause,
      );
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      const wholePath = performance.now() - start,
        fullRender = performance.now() - fullStart;
      await save("evidence-" + width + "-" + theme);
      await page.keyboard.press("Escape");
      sample.journeys.push({
        target: "02",
        activations_to_source: 3,
        full_text_extra: 1,
        lot_to_full_text_ms: Math.round(wholePath),
        pinned_source_render_ms: Math.round(shortRender),
        full_text_render_ms: Math.round(fullRender),
        source_http_to_headers_ms:
          timing && timing.receiveHeadersEnd >= 0 && timing.sendStart >= 0
            ? Math.round(timing.receiveHeadersEnd - timing.sendStart)
            : null,
      });
      await page.goBack();
      await page.waitForSelector(blocker, { visible: true });
      await page.goBack();
      await page.waitForFunction(
        (key) =>
          document.activeElement?.getAttribute("data-return-focus") === key,
        {},
        "open-" + data.deal,
      );
      assert.ok(
        await page.$eval(
          group,
          (b) => b.getAttribute("aria-pressed") === "true",
        ),
      );
    }
    // Exercise warm reload: username/password are entered again before a deep link can fetch data.
    await page.setViewport({ width: 1440, height: 900 });
    await tap(focusKey("open-" + data.deal));
    await tap(focusKey("blocker-" + data.lots[1].bid));
    await page.reload({ waitUntil: "networkidle2" });
    await page.waitForSelector('input[type="password"]');
    assert.ok(
      !(await page.evaluate(() => document.body.innerText)).includes(
        data.title,
      ),
    );
    await signInFromForm(page, "seller", fixture.password);
    await waitText("核对条款原文");
    assert.equal(
      new URL(page.url()).searchParams.get("rowId"),
      data.lots[1].row,
    );
    await click("情报雷达");
    const kindButton = await page.waitForFunction(() =>
      [...document.querySelectorAll('[aria-label="情报类型"] button')].find(
        (b) => b.textContent.trim() === "采购",
      ),
    );
    await kindButton.asElement().click();
    const signal = await page.waitForSelector('[data-return-focus^="signal-"]');
    const original = await signal.evaluate((node) => ({
      key: node.dataset.returnFocus,
      title: node.querySelector(".font-semibold").textContent,
    }));
    const search = 'input[type="search"][placeholder="搜索事件、主体或来源"]';
    await page.type(search, original.title);
    await tap(focusKey(original.key));
    assert.equal(
      new URL(page.url()).searchParams.get("signalId"),
      original.key.slice(7),
    );
    assert.equal(
      await page.$eval(search, (node) => node.value),
      original.title,
    );
    await page.goBack();
    await page.waitForFunction(
      (k) => document.activeElement?.dataset.returnFocus === k,
      {},
      original.key,
    );
    assert.equal(
      await page.$eval(search, (node) => node.value),
      original.title,
    );
    assert.ok(
      await page.evaluate(() =>
        [...document.querySelectorAll('[aria-label="情报类型"] button')].some(
          (node) =>
            node.textContent.trim() === "采购" &&
            node.getAttribute("aria-pressed") === "true",
        ),
      ),
    );
    sample.radar_return = true;
    // Start with an ordinary page load. All business activations after login use the keyboard.
    await page.goto(web + "/commercial", { waitUntil: "networkidle2" });
    await signInFromForm(page, "seller", fixture.password);
    async function keyActivate(selector, text = "") {
      await page.waitForFunction(
        (q, t) =>
          [...document.querySelectorAll(q)].some(
            (n) => !t || n.textContent.trim() === t,
          ),
        {},
        selector,
        text,
      );
      for (let i = 0; i < 180; i++) {
        const reached = await page.evaluate(
          (q, t) =>
            document.activeElement?.matches(q) &&
            (!t || document.activeElement.textContent.trim() === t),
          selector,
          text,
        );
        if (reached) {
          await page.keyboard.press("Enter");
          return i;
        }
        await page.keyboard.press("Tab");
      }
      throw new Error("No keyboard route to " + (text || selector));
    }
    await keyActivate(group);
    await keyActivate(focusKey("open-" + data.deal));
    await keyActivate(focusKey("blocker-" + data.lots[1].bid));
    await keyActivate("button", "核对条款原文");
    await waitText("展开全文与版本");
    const evidenceStart = await page.$eval(
      '[aria-label="证据侧阅"]',
      (node) => node.innerText,
    );
    assert.ok(evidenceStart.includes(data.lots[1].clause));
    await save("clause-and-requirement");
    await keyActivate("button", "展开全文与版本");
    await page.waitForSelector("dialog[open]");
    await page.keyboard.press("Escape");
    await page.waitForFunction(
      () => document.activeElement?.textContent.trim() === "展开全文与版本",
    );
    sample.keyboard = {
      queue_to_pinned_source: true,
      escape_restores_focus: true,
    };
    // 640 CSS px is the available layout width of a 1280px desktop zoomed to 200%.
    await page.setViewport({ width: 640, height: 400 });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    sample.reflow_640_css_px = true;
    await page.setViewport({ width: 1440, height: 900 });
    await page.goto(web + "/commercial?layout=classic", {
      waitUntil: "networkidle2",
    });
    await signInFromForm(page, "seller", fixture.password);
    await click("客户与商机");
    await click(data.title, true);
    await click("政策与投标响应");
    await waitText("核查标包");
    assert.ok(
      await page.$('select:has(option[value="' + data.lots[1].bid + '"])'),
    );
    sample.classic_readback = true;
  }
  // Both versions get the same 100-row response, with only the list size and labels substituted.
  // Authentication, panels and click handlers still run in the real application.
  await page.evaluateOnNewDocument(() => {
    const original = window.fetch;
    window.fetch = async function (...args) {
      const response = await original.apply(this, args);
      if (
        !response.ok ||
        !new URL(response.url, location.href).pathname.endsWith(
          "/commercial/today",
        )
      )
        return response;
      const data = await response.clone().json(),
        row = data.evidence_needed[0] ?? data.actionable[0];
      if (!row) throw new Error("no fixture row for benchmark");
      const list = Array.from({ length: 100 }, (_, i) => ({
        ...row,
        id: "10000000-0000-4000-a000-" + String(i + 1).padStart(12, "0"),
        title: "合成队列第 " + (i + 1) + " 项",
        next_action: "核实第 " + (i + 1) + " 项材料",
      }));
      return new Response(
        JSON.stringify({
          ...data,
          actionable: list,
          evidence_needed: [],
          closed: [],
          exploration: [],
          assignments: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    };
  });
  await page.goto(web + "/commercial", { waitUntil: "networkidle2" });
  await signInFromForm(page, "seller", fixture.password);
  await page.waitForFunction(
    () => document.querySelectorAll(".cu-task-title").length === 100,
  );
  if (archive) {
    sample.percentile_baseline =
      "2.36 has no row-selection action in this list";
    return sample;
  }
  sample.local_selection = await page.evaluate(async () => {
    const times = [];
    let wrong = 0;
    const rows = [...document.querySelectorAll(".cu-task")];
    for (let i = 0; i < 30; i++) {
      const j = i < 20 ? i % 2 : (i * 7) % 100,
        title = rows[j].querySelector(".cu-task-title").textContent;
      const start = performance.now();
      rows[j].querySelector('button[aria-label^="查看摘要"]').click();
      await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      );
      times.push(performance.now() - start);
      if (
        !document.querySelector(".cu-focus").textContent.includes(title) ||
        rows[j].dataset.selected !== "true"
      )
        wrong++;
    }
    const sorted = [...times].sort((a, b) => a - b);
    return {
      rows: rows.length,
      n: times.length,
      alternating_ab: 20,
      wrong,
      median_ms: Math.round((sorted[14] + sorted[15]) / 2),
      p95_ms: Math.round(sorted[28]),
      samples_ms: times.map(Math.round),
    };
  });
  assert.equal(sample.local_selection.wrong, 0);
  assert.ok(
    sample.local_selection.p95_ms <= 150,
    JSON.stringify(sample.local_selection),
  );
  return sample;
}
