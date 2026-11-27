import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { createHash } from "node:crypto";
import path from "node:path";
import { seedUxCase } from "./r7_ux_fixture.mjs";
import { signInFromForm } from "./r5_browser_signin.mjs";

// Invoked by r5_delivery_browser.mjs <receipt.json> --visual-assets.
// Both accounts and all opportunities come from its private one-run fixture.
export async function verifyCommercialVisualAssets({
  page,
  web,
  api,
  fixture,
  receipt,
  production,
}) {
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  assert.ok(fixture.synthetic && fixture.other_space_id !== fixture.space_id);
  const folder = path.dirname(receipt);
  await fs.mkdir(folder, { recursive: true });
  const viewports = [];
  const forms = [];
  async function display(width, height, theme) {
    await page.setViewport({ width, height });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: theme },
    ]);
  }
  async function navigate(query = {}) {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams(query);
    await page.goto(url.href, { waitUntil: "domcontentloaded" });
    await page.waitForSelector('input[autocomplete="username"]', {
      visible: true,
    });
  }
  async function checkImages(selector) {
    const dimensions = await page.$$eval(selector, async (images) => {
      await Promise.all(images.map((img) => img.decode()));
      return images.map((img) => ({
        pathname: new URL(img.currentSrc).pathname,
        natural: [img.naturalWidth, img.naturalHeight],
        rendered: [img.offsetWidth, img.offsetHeight],
        alt: img.alt,
      }));
    });
    assert.ok(
      dimensions.length &&
        dimensions.every(
          (i) =>
            i.natural.every((n) => n > 0) && i.rendered.every((n) => n > 0),
        ),
    );
    return dimensions;
  }
  async function screenshot(name, target) {
    if (target)
      await page.$eval(target, (el) =>
        el.scrollIntoView({ block: "center", behavior: "instant" }),
      );
    await page.evaluate(() => document.fonts.ready);
    const state = await page.evaluate(() => ({
      viewport: [innerWidth, innerHeight],
      content_width: document.documentElement.scrollWidth,
      dark: matchMedia("(prefers-color-scheme: dark)").matches,
    }));
    assert.ok(
      state.content_width <= state.viewport[0] + 1,
      JSON.stringify({ name, ...state }),
    );
    await page.screenshot({ path: path.join(folder, name + ".png") });
    viewports.push({ screenshot: name + ".png", ...state });
  }
  const queue = "[data-work-queue-empty]";
  const brand = '.cu-brand img[src="/icon.svg"]';
  const nav = 'nav[aria-label="商机分区"]';
  const expectedLabels = [
    "概览与行动",
    "售前与投标",
    "交付与服务",
    "资料与历史",
  ];
  await display(1366, 900, "light");
  await navigate();
  await page.waitForSelector(brand, { visible: true });
  const loginBrand = (await checkImages(brand))[0];
  assert.equal(loginBrand.alt, "");
  assert.deepEqual(loginBrand.rendered, [32, 32]);
  const icons = await page.$$eval('link[rel~="icon"]', (entries) =>
    entries.map((el) => new URL(el.href).pathname),
  );
  assert.ok(
    icons.includes("/icon.svg") && icons.includes("/favicon.ico"),
    JSON.stringify(icons),
  );
  const fingerprints = {};
  for (const [pathname, source] of [
    ["/icon.svg", "../src/app/icon.svg"],
    ["/favicon.ico", "../src/app/favicon.ico"],
    [
      "/commercial-art/project-folder.webp",
      "../public/commercial-art/project-folder.webp",
    ],
  ]) {
    const response = await fetch(new URL(pathname, web));
    assert.equal(response.status, 200);
    const actual = Buffer.from(await response.arrayBuffer());
    assert.ok(
      actual.equals(await fs.readFile(new URL(source, import.meta.url))),
    );
    fingerprints[pathname] = createHash("sha256").update(actual).digest("hex");
  }
  await screenshot("login-light");
  for (const [edition, query, width, height, theme] of [
    ["2.36.1", { layout: "stable" }, 1366, 900, "light"],
    ["2.36.2", {}, 1280, 800, "dark"],
    ["2.36.2", {}, 390, 844, "light"],
  ]) {
    await display(width, height, theme);
    await navigate(query);
    await signInFromForm(page, "separate-team", fixture.password);
    await page.waitForSelector(
      '.commercial-shell[data-workbench="' + edition + '"]',
    );
    await page.waitForSelector(queue + ' img[alt=""]', { visible: true });
    const art = (await checkImages(queue + " img"))[0];
    assert.equal(art.alt, "");
    assert.equal(
      await page.$eval(queue + " h3", (el) => el.textContent),
      "当前还没有可见商机",
    );
    const background = await page.$eval(
      queue,
      (el) => getComputedStyle(el).backgroundColor,
    );
    const cta = queue + " button";
    assert.match(await page.$eval(cta, (el) => el.textContent), /查看情报雷达/);
    await screenshot("empty-" + theme + "-" + width, queue);
    if (edition === "2.36.2") {
      const owner = ".cu-desk-controls label:first-child select";
      const mine = await page.$eval(
        owner,
        (el) => [...el.options].find((opt) => opt.text === "本人").value,
      );
      await page.select(owner, mine);
      await page.waitForFunction(() =>
        document
          .querySelector(".cu-desk")
          ?.textContent.includes("当前筛选没有匹配的商机"),
      );
      assert.equal(await page.$(queue), null);
      await page.select(owner, "");
      await page.waitForSelector(cta, { visible: true });
    }
    await page.focus(cta);
    await page.keyboard.press("Enter");
    await page.waitForFunction(
      () => new URL(location.href).searchParams.get("tab") === "intelligence",
    );
    forms.push({
      workbench: edition,
      width,
      theme,
      art,
      background,
      keyboard_opened_radar: true,
    });
  }
  assert.notEqual(forms[0].background, forms[1].background);
  await display(1366, 900, "light");
  const project = await seedUxCase(api, fixture);
  await navigate({
    tab: "business",
    space: fixture.space_id,
    opportunityId: project.deal,
    section: "overview",
  });
  await signInFromForm(page, "seller", fixture.password);
  await page.waitForSelector(nav + " button > svg", { visible: true });
  const sections = await page.$$eval(nav + " button", (nodes) =>
    nodes.map((el) => ({
      label: el.textContent.trim(),
      svg: el.querySelectorAll("svg").length,
      decorative:
        el.querySelector("svg")?.getAttribute("aria-hidden") === "true",
    })),
  );
  assert.deepEqual(
    sections.map((s) => s.label),
    expectedLabels,
  );
  assert.ok(sections.every((s) => s.svg === 1 && s.decorative));
  const sidebarBrand = (await checkImages(brand))[0];
  assert.equal(sidebarBrand.pathname, loginBrand.pathname);
  await page.focus(nav + ' [data-return-focus="group-delivery"]');
  await page.keyboard.press("Enter");
  await page.waitForSelector(
    nav + ' [data-return-focus="group-delivery"][aria-current="page"]',
  );
  await page.click(nav + ' [data-return-focus="group-overview"]');
  const readyOverview = () =>
    page.waitForFunction(
      () =>
        document.querySelectorAll('table[aria-label="标包核查"] tbody tr').length >=
          2 &&
        !document
          .querySelector("#commercial-content")
          .textContent.includes("正在读取标包与项目行动"),
    );
  await readyOverview();
  await screenshot("project-sections-light", nav);
  await display(390, 844, "dark");
  const mobile = ".cu-section-choice select";
  await page.waitForSelector(mobile, { visible: true });
  await page.select(mobile, "delivery");
  await page.waitForFunction(
    () => new URL(location.href).searchParams.get("section") === "delivery",
  );
  assert.equal(await page.$eval(mobile, (el) => el.value), "delivery");
  await page.select(mobile, "overview");
  await page.waitForFunction(
    () => new URL(location.href).searchParams.get("section") === "overview",
  );
  assert.equal(
    await page.$eval(
      ".cu-section-choice",
      (el) => el.querySelectorAll('svg[aria-hidden="true"]').length,
    ),
    1,
  );
  await readyOverview();
  await screenshot("project-sections-dark-390", mobile);
  assert.equal(await page.$(queue), null);
  await navigate({ tab: "today", space: fixture.space_id });
  await signInFromForm(page, "seller", fixture.password);
  await page.waitForFunction(() =>
    [
      ...document.querySelectorAll(
        'nav[aria-label="选择工作队列"] button span',
      ),
    ].some((el) => Number(el.textContent) > 0),
  );
  assert.equal(await page.$(queue), null);
  return {
    populated_queue_has_no_illustration: true,
    filtered_zero_results_have_no_illustration: true,
    verified_at: new Date().toISOString(),
    build: production ? "production" : "development",
    environment:
      "authenticated disposable SQLite, mock providers, isolated headless Chrome on loopback",
    login_brand: loginBrand,
    sidebar_brand: sidebarBrand,
    browser_icons: icons,
    asset_sha256: fingerprints,
    empty_queue: forms,
    project_sections: sections,
    mobile_section_selection: true,
    viewports,
  };
}
