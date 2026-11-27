import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyR8Layout({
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
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const token = (await login.json()).access_token;
  const need = "园区边缘节点兼容性与国产加速卡接口复验";
  const seeded = await fetch(
    api + "/api/commercial/opportunities/" + data.deal + "/citations",
    {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        field: "系统验收",
        disposition: "missing",
        reason: need,
        owner_id: fixture.participants.sa,
        idempotency_key: "r8-layout-gap",
      }),
    },
  );
  assert.ok(seeded.ok);
  const route = async (user, params) => {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({ ...params, space: fixture.space_id });
    await page.goto(url.href, { waitUntil: "domcontentloaded" });
    await signInFromForm(page, user, fixture.password);
  };
  async function activate(selector, text) {
    const h = await page.waitForFunction(
      (s, t) =>
        [...document.querySelectorAll(s)].find(
          (n) => n.getClientRects().length && n.innerText.trim() === t,
        ),
      {},
      selector,
      text,
    );
    await h.asElement().focus();
    await page.keyboard.press("Enter");
    await h.dispose();
  }
  const ready = (s, t) =>
    page.waitForFunction(
      (sel, text) => document.querySelector(sel)?.innerText.includes(text),
      {},
      s,
      t,
    );
  const screens = [];
  async function sample(section, action, width, theme, key) {
    const el = await page.waitForFunction(
      (s, name) =>
        [...document.querySelector(s).querySelectorAll("button")].find(
          (b) => b.getClientRects().length && b.textContent.trim() === name,
        ),
      {},
      section,
      action,
    );
    await el.asElement().focus();
    await el.dispose();
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise((r) =>
        requestAnimationFrame(() => requestAnimationFrame(r)),
      );
      await Promise.allSettled(
        document
          .getAnimations()
          .filter((a) => a instanceof CSSTransition)
          .map((a) => a.finished),
      );
    });
    const result = await page.evaluate(
      (s, label) => {
        const target = document.activeElement;
        target.scrollIntoView({ block: "center", behavior: "instant" });
        const rect = target.getBoundingClientRect();
        const main = document.querySelector("main").getBoundingClientRect();
        const sc = document.querySelector(s);
        const center = document.elementFromPoint(
          (rect.left + rect.right) / 2,
          (rect.top + rect.bottom) / 2,
        );
        const outside = [...sc.querySelectorAll("button,input,select,textarea")]
          .filter((v) => {
            const b = v.getBoundingClientRect();
            return b.width > 0 && (b.right > innerWidth + 1 || b.left < -1);
          })
          .map((v) => v.name || v.textContent.trim())
          .slice(0, 6);
        return {
          css_width: innerWidth,
          document_width: document.documentElement.scrollWidth,
          workspace_right: Math.round(main.right),
          action: target.textContent.trim(),
          focus_and_hit:
            sc.contains(target) &&
            target.contains(center) &&
            target.textContent.trim() === label,
          outside,
          action_rect: [rect.x, rect.y, rect.width, rect.height].map(
            Math.round,
          ),
          hit_element: center?.tagName || null,
          background: getComputedStyle(
            document.querySelector(".commercial-shell"),
          ).backgroundColor,
          dark: matchMedia("(prefers-color-scheme: dark)").matches,
        };
      },
      section,
      action,
    );
    assert.ok(
      result.document_width <= width + 1 &&
        result.workspace_right <= width + 1 &&
        result.focus_and_hit &&
        !result.outside.length,
      key + " " + JSON.stringify(result),
    );
    assert.equal(result.dark, theme === "dark");
    await save(key + "-" + theme + "-" + width);
    screens.push({ page: key, ...result });
  }
  for (const [width, height, theme] of [
    [390, 844, "light"],
    [1280, 800, "dark"],
  ]) {
    await page.setViewport({ width, height });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: theme },
    ]);
    await route("seller", { tab: "portfolio" });
    const demands = 'section[aria-label="需求取舍"]';
    await activate(demands + " button", need);
    await ready(demands, data.title);
    if (width === 390) {
      const columns = await page.$$eval(
        demands + " tbody tr:first-child td",
        (nodes) =>
          nodes.map((n) => [
            n.dataset.label,
            getComputedStyle(n, "::before").content,
          ]),
      );
      assert.deepEqual(
        columns.map((c) => c[0]),
        ["客户", "商机", "缺口记录", "最近取舍"],
      );
      assert.ok(
        columns.every(([label, content]) => content.includes(label)),
        JSON.stringify(columns),
      );
    }
    await sample(demands, need, width, theme, "product-demand");
    await activate("main button", "商机组合复盘");
    const board = 'section[aria-label="商机组合复盘"]';
    await ready(board, "当前可读商机");
    await page.click(board + " summary");
    await ready(board, data.title);
    await page.click(board + " summary");
    await sample(board, "留存本次商机基线", width, theme, "project-portfolio");
    await route("seller", { tab: "intelligence" });
    await click("信号检索");
    await page.waitForSelector("input[maxlength='100']");
    const field = await page.waitForFunction(() =>
      Array.from(document.querySelectorAll("label"))
        .find((l) => l.firstElementChild?.textContent === "采购主体")
        ?.querySelector("input"),
    );
    await field.asElement().type("华东");
    await field.dispose();
    await activate("main button", "应用检索条件");
    await ready("main", "第 02 包采购公告");
    await sample("main", "应用检索条件", width, theme, "signal-search");
    await route("sa", {
      tab: "business",
      opportunityId: fixture.opportunity_id,
      section: "delivery",
      tool: "delivery",
    });
    await activate("summary", "交付材料签收");
    const handoff = 'section[aria-label="交付材料签收"]';
    await page.waitForSelector(handoff + " [name=materials]", {
      visible: true,
    });
    await page.type(handoff + " [name=materials]", "接口联调验收单");
    await sample(
      handoff,
      "冻结交接材料清单",
      width,
      theme,
      "delivery-materials",
    );
    const materials = handoff + " [name=materials]";
    await page.$eval(materials, (el) => {
      el.focus();
      el.select();
    });
    await page.keyboard.press("Backspace");
    await page.waitForFunction(
      (s) => document.querySelector(s)?.value === "",
      {},
      materials,
    );
  }
  assert.notEqual(screens[0].background, screens[4].background);
  return {
    surfaces: ["需求取舍", "商机组合复盘", "信号检索", "交付材料签收"],
    screens,
  };
}
