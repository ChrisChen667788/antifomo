import assert from "node:assert/strict";
import { writeFileSync, mkdirSync } from "node:fs";
import { open, launch } from "../r26/session.mjs";
const result = [];
mkdirSync("viewport", { recursive: true });
async function check(browser, engine, en) {
  const { ctx, p, faults } = await open(browser, "admin", {
    width: 390,
    height: 844,
    touch: true,
    dark: en,
    en,
  });
  const key = engine + "-" + (en ? "en" : "zh");
  const row = { engine, en, ok: false, writes: 0, states: [] };
  result.push(row);
  await p.route("**/*", (r) => {
    if (["GET", "HEAD", "OPTIONS"].includes(r.request().method()))
      return r.fallback();
    row.writes++;
    return r.abort();
  });
  const q = p.getByRole("searchbox", {
    name: en ? "Search joint actions" : "搜索共同行动",
  });
  try {
    p.setDefaultTimeout(12000);
    await p.locator("[data-chapter=steps]").tap();
    await q.fill("林岚");
    await q.evaluate((el) =>
      window.scrollBy({
        top: el.getBoundingClientRect().top - 590,
        behavior: "instant",
      }),
    );
    for (const [width, height] of [
      [390, 352],
      [844, 390],
      [320, 640],
    ]) {
      await p.setViewportSize({ width, height });
      await p.waitForFunction(() => {
        const el = document.activeElement;
        const box = el.getBoundingClientRect();
        return (
          el.matches("input[type=search]") &&
          box.top >= visualViewport.offsetTop - 1 &&
          box.bottom <= visualViewport.offsetTop + visualViewport.height + 1
        );
      });
      await p.waitForTimeout(210);
      const field = await q.evaluate((el) => {
        const r = el.getBoundingClientRect(),
          v = visualViewport;
        return {
          font: parseFloat(getComputedStyle(el).fontSize),
          focused: el === document.activeElement,
          inView:
            r.top >= v.offsetTop - 1 && r.bottom <= v.height + v.offsetTop + 1,
          overflow: document.documentElement.scrollWidth - innerWidth,
        };
      });
      row.states.push({ width, height, ...field });
      assert.ok(
        field.inView &&
          field.focused &&
          field.font >= 16 &&
          field.overflow <= 1,
        JSON.stringify(field),
      );
      assert.equal(await q.inputValue(), "林岚");
      await p.screenshot({ path: "viewport/" + key + "-" + width + ".png" });
    }
    // Keyboard path and roles for assistive technology, without desktop speech.
    await q.press("Tab");
    const select = p.locator(
      'select[aria-label="' + (en ? "Action scope" : "行动范围") + '"]',
    );
    assert.ok(await select.evaluate((el) => el === document.activeElement));
    await p.keyboard.press("Shift+Tab");
    assert.ok(await q.evaluate((el) => el === document.activeElement));
    const snapshot = await p.locator("[data-reading-switch]").ariaSnapshot();
    assert.equal((snapshot.match(/- button /g) || []).length, 5);
    assert.equal((snapshot.match(/\[pressed\]/g) || []).length, 1);
    row.accessibleSelection = true;
    await p.locator("[data-chapter=all]").tap();
    await p.addStyleTag({
      content:
        "html{font-size:200%!important} .r21-page :is(h2,h3,span,small,label,p,b,button,summary,strong,select,input,dt,dd){font-size:1.5rem!important;line-height:1.5!important}",
    });
    await p.waitForTimeout(230);
    row.scaled = await p.evaluate(() => {
      const region = document.querySelector("[data-reading]");
      return {
        pageOver: document.documentElement.scrollWidth - innerWidth,
        controls: [
          ...region.querySelectorAll("button,summary,select,input"),
        ].filter((e) => e.offsetHeight).length,
        over: [...region.querySelectorAll("button,summary")]
          .filter(
            (el) =>
              el.getBoundingClientRect().height &&
              (el.getBoundingClientRect().right > innerWidth + 2 ||
                el.getBoundingClientRect().left < -2),
          )
          .map((el) => el.tagName),
        font: parseFloat(
          getComputedStyle(region.querySelector("[data-chapter]")).fontSize,
        ),
      };
    });
    await p.screenshot({ path: "viewport/" + key + "-large.png" });
    assert.ok(
      row.scaled.font >= 30 &&
        row.scaled.pageOver <= 1 &&
        row.scaled.over.length === 0,
      JSON.stringify(row.scaled),
    );
    assert.deepEqual(faults, []);
    assert.equal(row.writes, 0);
    row.ok = true;
    console.log(key, "viewport pass");
  } catch (e) {
    console.log(key, e.stack.slice(0, 385));
    await p.screenshot({ path: "viewport/" + key + "-failure.png" });
  } finally {
    await ctx.close();
    writeFileSync(
      "viewport/checks.json",
      JSON.stringify(result, null, 2) + "\n",
    );
  }
}
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const en of [false, true]) await check(browser, engine, en);
  } finally {
    await browser.close();
  }
}
assert.ok(result.length === 4 && result.every((r) => r.ok));
