// Shared exercise for the isolated authenticated console. No customer fixtures.
import assert from "node:assert/strict";

const item = (page, key) => page.locator('[data-desk="' + key + '"]');
export async function exercise(page) {
  const button = (key) => item(page, key);
  const click = (key) => button(key).click();
  const getFocus = () =>
    page.evaluate(() => document.activeElement?.dataset.desk);
  await page.locator(".afdesk").waitFor();
  const width = page.viewportSize().width;
  if (width >= 1200) {
    for (const [index, initial] of [
      [0, 35],
      [1, 27],
    ]) {
      const grip = page.locator(".ad-divider").nth(index);
      await grip.press("ArrowRight");
      assert.equal(
        Number(await grip.getAttribute("aria-valuenow")),
        initial + (index ? -2 : 2),
      );
      await grip.press("Enter");
      assert.equal(Number(await grip.getAttribute("aria-valuenow")), initial);
    }
    await click("table");
    const sticky = await page.locator(".ad-grid").evaluate((w) => {
      const x = () =>
        Array.from(w.querySelectorAll("tbody tr:first-child > *")).map(
          (td) => td.getBoundingClientRect().x,
        );
      const before = x();
      w.scrollLeft = w.scrollWidth;
      const after = x();
      w.scrollLeft = 0;
      return before.map((p, i) => Math.round(p - after[i]));
    });
    assert.deepEqual(sticky.slice(0, 2), [0, 0]);
    assert(sticky[2] > 10);
  }
  await click("go-customer");
  const graph = () =>
    page
      .locator("[data-node]")
      .evaluateAll((xs) => xs.map((x) => [x.dataset.node, x.textContent]));
  const nodes = await graph();
  await click("accessible");
  assert.deepEqual(await graph(), nodes);
  await click("go-quote");
  await click("back");
  assert.equal(await getFocus(), "go-customer");
  await click("to-row");
  assert.equal(await getFocus(), "selected");
  await click("go-source");
  const previous = await button("review").inputValue();
  if (previous) {
    await click("save");
    assert.equal(
      await page.locator(".ad-status").textContent(),
      "草稿没有变化。",
    );
    assert.equal(await page.locator("#verify").isVisible(), false);
  }
  const note =
    previous === "已核对交付范围，待商务确认有效期。"
      ? "交付范围已确认，待补充报价有效期凭据。"
      : "已核对交付范围，待商务确认有效期。";
  await button("review").fill(note);
  await click("save");
  const committed = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" && r.url().endsWith("/enterprise/desk"),
  );
  await page.locator("#verify button[value=proceed]").click();
  assert.equal((await committed).status(), 200);
  await page.waitForFunction(
    (note) =>
      document.querySelector(".ad-notes small:not(.ad-edit-hint)") &&
      document.querySelector("[data-desk=review]")?.value === note,
    note,
  );
  const read = page.waitForResponse(
    (r) =>
      r.request().method() === "GET" && r.url().endsWith("/enterprise/desk"),
  );
  await click("compare");
  const data = await (await read).json();
  assert.equal(data.state.rows[0].fields.review, note);
  await page.waitForFunction(
    () => document.querySelector(".ad-status")?.textContent?.length > 0,
  );
  assert.equal(
    await page.evaluate(
      (expected) => JSON.stringify(sessionStorage).includes(expected),
      note,
    ),
    false,
  );
  await page.evaluate(() => scrollTo(0, 0));
}
