// Use node scripts/r16_pipeline_ui.mjs --workbench-review. Only local synthetic data.
import assert from "node:assert/strict";
export async function review({ open, snap, web, report }) {
  const page = await open("today", "sa");
  const find = 'input[aria-label="搜索队列"]';
  const rows = ".cu-desk table tbody th";
  const count = async (n) =>
    page.waitForFunction(
      (s, n) => document.querySelectorAll(s).length === n,
      {},
      rows,
      n,
    );
  const viewport = async (width, height) => page.setViewport({ width, height });
  const scheme = async (value) =>
    page.emulateMediaFeatures([{ name: "prefers-color-scheme", value }]);
  const go = async (s) => {
    await page.waitForSelector(s, { visible: true });
    await page.click(s);
  };
  await count(10);
  await snap(page, "queue", "指定给我");
  await scheme("dark");
  await snap(page, "queue-dark", "智能客服");
  await viewport(390, 844);
  await snap(page, "queue-narrow", "智能客服");
  await go('[aria-label="展开工作台导航"]');
  await snap(page, "drawer", "退出登录");
  await page.keyboard.press("Escape");
  await scheme("light");
  await viewport(1440, 990);
  await page.keyboard.down("Control");
  await page.keyboard.press("k");
  await page.keyboard.up("Control");
  await page.waitForSelector(
    'dialog[open] input[aria-label="搜索工作台入口"]',
    { visible: true },
  );
  await page.keyboard.sendCharacter("工单");
  await snap(page, "launcher", "交付与服务");
  await page.keyboard.press("Escape");
  await go(".af-shortcuts button:nth-child(2)");
  await count(1);
  await go(".af-shortcuts button:nth-child(2)");
  await count(10);
  await page.focus(find);
  await page.keyboard.sendCharacter("东亭 客服");
  await count(1);
  assert(!decodeURIComponent(page.url()).includes("东亭"));
  await snap(page, "filtered", "回车打开");
  await page.keyboard.press("Enter");
  await page.waitForSelector('[aria-label="查找商机工具"]', { visible: true });
  await page.goBack();
  await page.waitForSelector(find);
  await count(1);
  assert.equal(await page.$eval(find, (s) => s.value), "东亭 客服");
  await page.focus(find);
  await page.keyboard.press("Escape");
  await count(10);
  await page.keyboard.down("Control");
  await page.keyboard.press("k");
  await page.keyboard.up("Control");
  await page.waitForSelector("dialog[open] input");
  await page.keyboard.sendCharacter("工单");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () =>
      document.querySelector(".cu-sidebar [aria-current=page]")?.textContent ===
      "交付与服务",
  );
  await go(".cu-sidebar .cu-brand");
  await count(10);
  await page.goto(web + "/commercial", { waitUntil: "domcontentloaded" });
  await page.waitForSelector("input[type=password]:enabled");
  await page.waitForFunction(
    () => document.querySelector(".af-mural>img")?.naturalWidth > 500,
  );
  await snap(page, "login", "登录团队空间");
  await go('[aria-label="显示密码"]:enabled');
  await page.waitForSelector("#team-secret[type=text]");
  await go('[aria-label="隐藏密码"]');
  await page.waitForSelector("#team-secret[type=password]");
  await scheme("dark");
  await snap(page, "login-dark", "登录团队空间");
  await viewport(390, 844);
  await scheme("light");
  await snap(page, "login-mobile", "登录团队空间");
  report.verified = {
    rows: 10,
    today: 1,
    search_and_restore: true,
    brand_preserves_session: true,
    password_visibility: true,
  };
}
