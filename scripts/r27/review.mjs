// Run from the evidence directory with the isolated r26/session fixture.
// No secrets, live accounts, desktop control or remote services.
import fs from "node:fs";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { launch, open } from "../r26/session.mjs";

const require = createRequire(import.meta.url);
const checks = [];
fs.mkdirSync("review", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const en of [false, true]) {
      const name = engine + (en ? "-en" : "-zh");
      const { p, ctx, faults } = await open(browser, "admin", {
        width: en ? 1024 : 1440,
        height: en ? 760 : 960,
        en,
        dark: en,
      });
      const is = async (message, condition) => {
        assert.ok(await condition, name + " " + message);
        checks.push({ name, message });
      };
      const shot = async (id) => {
        await p.mouse.move(0, 0);
        await p.screenshot({ path: "review/" + name + "-" + id + ".png" });
      };
      const focused = (item) =>
        item.evaluate((el) => el === document.activeElement);
      const element = (key) => p.locator('[data-section="' + key + '"]');
      const launchButton = p.getByRole("button", {
        name: en ? "Browse project tools" : "浏览全部流程",
      });
      const dialog = p.locator("dialog:has([data-choice])");
      await element("contacts").waitFor();
      await launchButton.focus();
      await p.keyboard.press("Enter");
      await dialog.waitFor();
      await is(
        "11 workflows, three groups",
        (await dialog.locator("section").count()) === 3 &&
          (await dialog.locator("[data-choice]").count()) === 11,
      );
      await is(
        "current tool receives focus",
        focused(dialog.locator('[aria-current="page"]')),
      );
      await shot("directory");
      await p.addScriptTag({ path: require.resolve("axe-core/axe.min.js") });
      const violations = await dialog.evaluate(async (el) =>
        (
          await window.axe.run(el, {
            runOnly: {
              type: "tag",
              values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
            },
          })
        ).violations.map((v) => v.id),
      );
      await is(
        "dialog accessibility " + violations.join(","),
        !violations.length,
      );
      for (const [key, tool] of [
        ["ArrowRight", "terms"],
        ["End", "handoff"],
        ["ArrowDown", "work"],
        ["ArrowUp", "handoff"],
        ["Home", "work"],
        ["ArrowLeft", "practice"],
      ]) {
        await p.keyboard.press(key);
        await is(
          key + " to " + tool,
          focused(dialog.locator('[data-choice="' + tool + '"]')),
        );
      }
      await p.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
      await is("Escape restores trigger", focused(launchButton));
      await launchButton.click();
      await dialog.locator("[data-choice=dealroom]").click();
      await is("same tool keeps context", focused(launchButton));
      const active = p.locator(".r21-nav [aria-current]");
      await active.focus();
      await p.keyboard.press("End");
      const last = p.locator(".r21-nav button").last();
      await is(
        "last tool unobstructed",
        last.evaluate((el) => {
          const to = el.getBoundingClientRect(),
            from = el.parentElement.getBoundingClientRect();
          return (
            el === document.activeElement &&
            to.right <= from.right + 1 &&
            to.left >= from.left - 1
          );
        }),
      );
      const filter = element("contacts").locator("button[aria-pressed]");
      await filter.click();
      const count = () => p.locator('[data-section^="contact-"]').count();
      const expectedFollowUps = async () =>
        JSON.stringify(
          await p
            .locator('[data-section^="contact-"]')
            .evaluateAll((nodes) => nodes.map((n) => n.dataset.section).sort()),
        ) ===
        JSON.stringify([
          "contact-legal",
          "contact-procurement",
          "contact-security",
        ]);
      await is(
        "2 direct risks and legal relying on procurement",
        expectedFollowUps(),
      );
      await element("contact-security")
        .locator("button[aria-label]")
        .last()
        .click();
      await p.waitForSelector('[data-section="contact-technical"]:focus');
      await is("temporary unfilter", (await count()) === 6);
      await element("contact-technical")
        .locator("button[aria-label]")
        .last()
        .click();
      await p.waitForSelector('[data-section="contact-sponsor"]:focus');
      await p.locator(".r23-strip[data-pinned]").waitFor();
      await is(
        "focused contact below sticky bar",
        (await element("contact-sponsor").boundingBox()).y >=
          (await p.locator(".r22-switch").boundingBox()).height - 1,
      );
      await shot("trace");
      await element("contact-sponsor")
        .getByRole("button", {
          name: en ? /Return to Security/ : /返回 安全评审/,
        })
        .click();
      await p.waitForSelector('[data-section="contact-security"]:focus');
      await is(
        "multi-hop back to filter",
        (await expectedFollowUps()) &&
          (await filter.getAttribute("aria-pressed")) === "true",
      );
      await p.locator(".desk-return").click();
      await p.waitForFunction(() => window.scrollY === 0);
      await is("return focus", focused(p.locator("main")));
      await launchButton.click();
      await dialog.locator("[data-choice=terms]").click();
      await p.waitForFunction(
        () => new URL(location.href).searchParams.get("tool") === "terms",
      );
      await is("actual tool switch", !(await dialog.isVisible()));
      await launchButton.click();
      await dialog.waitFor();
      await dialog.evaluate((el) => {
        const sizes = Array.from(el.querySelectorAll("*:not(svg,svg *)")).map(
          (e) => [e, parseFloat(getComputedStyle(e).fontSize)],
        );
        sizes.forEach(([e, size]) =>
          e.style.setProperty("font-size", size * 2 + "px", "important"),
        );
      });
      await p.keyboard.press("End");
      await is(
        "200 percent text directory reflow",
        dialog.evaluate(
          (el) =>
            el.scrollWidth <= el.clientWidth + 1 &&
            el.contains(document.activeElement),
        ),
      );
      await p.setViewportSize({ width: 768, height: 800 });
      await dialog.waitFor({ state: "hidden" });
      await is(
        "resize restores native picker",
        focused(p.locator(".r22-picker select")),
      );
      await is("no uncaught errors", !faults.length);
      await ctx.close();
      console.log(name, checks.length);
    }
  } finally {
    fs.writeFileSync("review/checks.json", JSON.stringify(checks, null, 2));
    await browser.close();
  }
}
