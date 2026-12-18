// Run with node scripts/r16_pipeline_ui.mjs --global-handoff on an isolated synthetic bid.
import assert from "node:assert/strict";

export async function review({ open, fill, snap, report }) {
  const p = await open("business", "owner", "overview");
  const toggle = "button[aria-label='跨时区交接']";
  const preview = "pre[aria-label='交接摘要预览']";
  async function position(gap) {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await p.$eval(
      toggle,
      (n, gap) => {
        n.blur();
        n.scrollIntoView({ block: "start", behavior: "instant" });
        const parents = [];
        for (
          let parent = n.parentElement;
          parent;
          parent = parent.parentElement
        ) {
          if (
            parent.scrollHeight > parent.clientHeight &&
            parent.scrollTop > 0
          ) {
            parents.push(parent);
            parent.scrollBy({
              top: n.getBoundingClientRect().top - gap,
              behavior: "instant",
            });
            break;
          }
        }
        if (!parents.length)
          window.scrollBy({
            top: n.getBoundingClientRect().top - gap,
            behavior: "instant",
          });
      },
      gap,
    );
  }
  await p.waitForSelector(toggle, { visible: true });
  await p.focus(toggle);
  await p.keyboard.press("Enter");
  await p.waitForSelector(preview);
  const id = await p.$eval(
    "select[aria-label='交接事项']",
    (el) => el.options[1].value,
  );
  await fill(p, "交接事项", id);
  await fill(p, "接手地时区", "America/New_York");
  await p.waitForFunction(
    (s) => document.querySelector(s).textContent.includes("New York"),
    {},
    preview,
  );
  await position(180);
  await snap(p, "new-york", "Lot submission deadline");
  await fill(p, "摘要语言", "en");
  const text = await p.$eval(preview, (e) => e.textContent);
  assert(!/[\u4E00-\u9FA5]|2026-EXERCISE|P95/.test(text));
  assert(text.includes("Lot 01") && /UTC-0[45]:00/.test(text));
  await p.setViewport({ width: 390, height: 844 });
  await p.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await position(78);
  await snap(p, "mobile", "New York");
  await p.focus(preview);
  await p.keyboard.press("Escape");
  await p.waitForSelector(preview, { hidden: true });
  report.english = true;
  report.no_external_action = true;
  report.escapeFocus = await p.evaluate(
    (sel) => document.activeElement.matches(sel),
    toggle,
  );
  assert(report.escapeFocus);
}
