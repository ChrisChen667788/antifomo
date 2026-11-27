// Workbench checks in the launcher's disposable Chrome profile and loopback database.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { writeFile } from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

function renderedContrast() {
  const canvas = document.createElement("canvas").getContext("2d");
  function rgba(color) {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = color;
    canvas.fillRect(0, 0, 1, 1);
    return Array.from(canvas.getImageData(0, 0, 1, 1).data, (n) => n / 255);
  }
  function blend(top, bottom) {
    return top.slice(0, 3).map((v, i) => v * top[3] + bottom[i] * (1 - top[3]));
  }
  function luma(rgb) {
    return rgb.reduce(
      (n, v, i) =>
        n +
        [0.2126, 0.7152, 0.0722][i] *
          (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4),
      0,
    );
  }
  const samples = {};
  for (const [name, selector] of Object.entries({
    lot: ".cu-lot-key",
    gap: ".cu-lots th small",
    source: ".cu-lots .cu-citation",
    state: ".cu-lots .cu-state",
    primary: ".cu-lots .cu-button",
  })) {
    const el = document.querySelector(selector),
      ancestors = [];
    for (let node = el; node; node = node.parentElement)
      ancestors.unshift(node);
    assertVisible(el, name);
    const bg = ancestors.reduce(
      (background, node) =>
        blend(rgba(getComputedStyle(node).backgroundColor), background),
      [1, 1, 1],
    );
    const fg = blend(rgba(getComputedStyle(el).color), bg);
    const [hi, lo] = [luma(bg), luma(fg)].sort((a, b) => b - a);
    samples[name] = Number(((hi + 0.05) / (lo + 0.05)).toFixed(2));
  }
  function assertVisible(el, name) {
    if (!el?.checkVisibility() || !el.innerText.trim())
      throw Error("Missing contrast sample " + name);
  }
  return samples;
}

export async function verifyRedesignAccessibility({
  page,
  fixture,
  web,
  api,
  click,
  data,
}) {
  assert.equal(fixture.synthetic, true);
  assert.ok([web, api].every((url) => new URL(url).hostname === "127.0.0.1"));
  const browser = page.browser();
  assert.ok(
    browser
      .process()
      ?.spawnargs.some((arg) =>
        /--user-data-dir=.*\/af-doc-browser-[^/]+\/chrome-profile$/.test(arg),
      ),
    "Browser zoom test requires the launcher's disposable profile",
  );
  const link = new URL("/commercial", web);
  link.search = new URLSearchParams({
    space: fixture.space_id,
    tab: "business",
    opportunityId: data.deal,
    section: "overview",
  });
  await page.setViewport({ width: 1280, height: 800 });
  await page.goto(link.href, { waitUntil: "networkidle2" });
  await signInFromForm(page, "seller", fixture.password);
  const lot = data.lots.find((l) => l.key === "02");
  const selector = '[data-return-focus="cite-' + lot.bid + '"]';
  await page.waitForSelector(selector, { visible: true });
  const cdp = await page.createCDPSession();
  try {
    const { nodes } = await cdp.send("Accessibility.getFullAXTree");
    const labelled = (role, regex) =>
      nodes.some(
        (n) =>
          !n.ignored &&
          n.role?.value === role &&
          regex.test(n.name?.value || ""),
      );
    assert.ok(labelled("table", /^标包核查$/));
    for (const label of ["标包与依据", "资格与时点", "条款经办", "办理"])
      assert.ok(labelled("columnheader", new RegExp("^" + label + "$")), label);
    assert.ok(labelled("rowheader", /02.*知识检索平台/s));
    assert.ok(labelled("button", /核对.*02.*供应商授权书.*原文/));
    const rowheader = nodes.find(
      (n) =>
        !n.ignored &&
        n.role?.value === "rowheader" &&
        /02.*知识检索平台/s.test(n.name?.value || ""),
    );
    const axRow = nodes.find((n) => n.nodeId === rowheader.parentId);
    assert.deepEqual(
      axRow.childIds.map(
        (id) => nodes.find((n) => n.nodeId === id)?.role?.value,
      ),
      ["rowheader", "cell", "cell", "cell"],
    );
    for (const id of axRow.childIds)
      assert.ok(nodes.find((n) => n.nodeId === id)?.name?.value.trim());
    assert.ok(labelled("button", /准备.*02.*首访/));
    const contrast = {};

    for (const scheme of ["dark", "light"]) {
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: scheme },
      ]);
      await page.waitForFunction(
        (theme) =>
          getComputedStyle(
            document.querySelector(".commercial-shell"),
          ).colorScheme.includes(theme),
        {},
        scheme,
      );
      // Read the finished transition, just as the user sees the settled theme.
      await page.evaluate(async () => {
        await new Promise((resolve) =>
          requestAnimationFrame(() => requestAnimationFrame(resolve)),
        );
        const transitions = document
          .querySelector(".cu-lots")
          .getAnimations({ subtree: true });
        await Promise.allSettled(
          transitions.map((animation) => animation.finished),
        );
      });
      contrast[scheme] = await page.evaluate(renderedContrast);
      for (const [label, value] of Object.entries(contrast[scheme]))
        assert.ok(value >= 4.5, scheme + " " + label + " " + value);
    }
    assert.notDeepEqual(contrast.light, contrast.dark);
    const settings = await browser.newPage();
    let initial;
    let zoom;
    try {
      await settings.goto("chrome://settings/appearance");
      initial = await settings.evaluate(
        () => new Promise((r) => chrome.settingsPrivate.getDefaultZoom(r)),
      );
      await settings.evaluate(() => chrome.settingsPrivate.setDefaultZoom(2));
      await page.bringToFront();
      await page.waitForFunction(
        () => devicePixelRatio === 2 && innerWidth === 640,
      );
      // Returning from the settings tab triggers the same scope recheck as a user switching tabs.
      await page.locator(selector).wait();
      await page.focus(selector);
      // Move away and back using the keyboard, giving :focus-visible its real modality.
      await page.keyboard.press("Tab");
      await page.keyboard.down("Shift");
      await page.keyboard.press("Tab");
      await page.keyboard.up("Shift");
      zoom = await page.$eval(selector, (el) => {
        const rect = el.getBoundingClientRect();
        const x = Math.max(
            0,
            Math.min(innerWidth - 1, rect.x + rect.width / 2),
          ),
          y = Math.max(0, Math.min(innerHeight - 1, rect.y + rect.height / 2));
        const style = getComputedStyle(el);
        return {
          css_width: innerWidth,
          screen_layout_width: document.documentElement.scrollWidth,
          device_scale: devicePixelRatio,
          focused: document.activeElement === el,
          visible_focus:
            el.matches(":focus-visible") &&
            style.outlineStyle !== "none" &&
            parseFloat(style.outlineWidth) >= 2,
          uncovered: el.contains(document.elementFromPoint(x, y)),
        };
      });
      assert.ok(
        zoom.focused &&
          zoom.visible_focus &&
          zoom.uncovered &&
          zoom.screen_layout_width <= zoom.css_width + 1,
        JSON.stringify(zoom),
      );
      await page.keyboard.press("Enter");
      await page.waitForFunction(() =>
        document
          .querySelector('[aria-label="证据侧阅"] blockquote')
          ?.innerText.includes("供应商授权书"),
      );
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
        true,
      );
    } finally {
      if (typeof initial === "number")
        await settings.evaluate(
          (v) => chrome.settingsPrivate.setDefaultZoom(v),
          initial,
        );
      await settings.close();
      await page.bringToFront();
    }
    await click("展开全文与版本");
    await page.waitForSelector("dialog[open] h4");
    await page.waitForFunction(
      () => document.activeElement?.textContent === "返回条款",
    );
    const modal = (await cdp.send("Accessibility.getFullAXTree")).nodes;
    assert.ok(
      modal.some(
        (n) =>
          !n.ignored &&
          n.role?.value === "dialog" &&
          n.name?.value === "全文与版本",
      ),
    );
    assert.ok(
      !modal.some(
        (n) =>
          !n.ignored &&
          n.role?.value === "button" &&
          /准备.*02.*首访/.test(n.name?.value ?? ""),
      ),
    );
    // The native print pipeline paginates the current authorized version, including its non-screen print layout.
    await page.emulateMediaType("print");
    const bytes = await page.pdf({
      format: "A4",
      margin: { top: "12mm", right: "16mm", bottom: "12mm", left: "16mm" },
    });
    const text = execFileSync("pdftotext", ["-", "-"], {
      input: Buffer.from(bytes),
      encoding: "utf8",
    }).replace(/\s+/g, "");
    await page.emulateMediaType("screen");
    for (const content of [
      "第02包采购公告",
      "第1版",
      "供应商授权书",
      "引用位置",
      "https://tender.example/02",
    ])
      assert.ok(
        text.includes(content),
        "PDF omitted " + content + " " + text.slice(0, 250),
      );
    for (const control of [
      "返回条款",
      "打印所选修订",
      "退出登录",
      "切换工具",
      "工作队列",
      "关闭原文",
      "可读修订",
      "档案治理服务",
    ])
      assert.ok(
        !text.includes(control),
        "PDF includes unrelated text or control " + control,
      );
    const folder = process.env.R7_BROWSER_SCREENSHOTS;
    if (folder)
      await writeFile(path.join(folder, "lot-02-revision.pdf"), bytes);
    await page.keyboard.press("Escape");
    await page.waitForFunction(
      () => document.activeElement?.textContent === "展开全文与版本",
    );
    await page.keyboard.press("Escape");
    await page.waitForFunction(
      (sel) => document.activeElement === document.querySelector(sel),
      {},
      selector,
    );
    return {
      accessibility_tree: {
        table: "标包核查",
        column_headers: 4,
        lot_row_and_source_button: true,
        lot_cells_in_document_order: true,
        named_modal: true,
      },
      contrast,
      zoom: {
        method:
          "actual Chrome 200% default zoom on a disposable profile; restored",
        ...zoom,
      },
      dialog_keyboard_return: true,
      printed_revision: {
        physical_format: "A4",
        lot: "02",
        version: 1,
        quote_source_and_locator: true,
        workbench_controls_absent: true,
        pdf_bytes: bytes.length,
      },
    };
  } finally {
    await cdp.detach();
    await page.emulateMediaType("screen");
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: "light" },
    ]);
    await page.setViewport({ width: 1440, height: 900 });
  }
}
