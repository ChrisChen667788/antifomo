// node scripts/r16_pipeline_ui.mjs --regional-team. No real accounts, browsers or network targets.
import assert from "node:assert/strict";
export async function review({ open, snap, button, report, fixture }) {
  const page = await open("today", "owner");
  const choose = (s) => button(page, s);
  const see = async (name, text) => {
    console.log("checking", name);
    await snap(page, name, text);
  };
  const get = async (selector) => {
    await page.waitForSelector(selector, { visible: true });
    return page.$(selector);
  };
  page.on("response", (r) => {
    if (r.status() >= 400)
      console.log(r.status(), new URL(r.url()).pathname.split("/").pop());
  });
  try {
    await get(".r21-rail nav button");
    await see("opportunities", "Choose an opportunity");
    const search = 'input[type="search"]';
    const title = "智能客服坐席辅助";
    await page.focus(search);
    await page.keyboard.sendCharacter(title);
    await page.waitForFunction(
      () => document.querySelectorAll(".r21-rail nav button").length === 1,
    );
    await page.keyboard.press("Enter");
    await get(".r21-page textarea");
    await page.focus(search);
    await page.keyboard.press("Escape");
    await see("project", "Project guide");
    const note = " — verify original notice";
    await page.focus(".r21-page textarea");
    await page.keyboard.sendCharacter(note);
    await choose("简体中文");
    assert(
      (await page.$eval(".r21-page textarea", (node) => node.value)).includes(
        note,
      ),
    );
    await see("project-zh", "保存下一步");
    await choose("English");
    await choose("Save next action");
    await page.waitForFunction(() => document.body.innerText.includes("Saved"));
    await choose("Evidence & bids");
    await see("evidence", "Stage review");
    await choose("Staffing");
    await see("staffing", "Project team");
    await choose("Reviews & delivery");
    await see("restricted", "You do not hold a participating role");
    await choose("Staffing");
    await button(page, "Edit project roles and coverage", "summary");
    await page.select('select[name="user_id"]', fixture.accounts.owner.user_id);
    await page.select('select[name="role"]', "sales");
    await choose("Save settings");
    await see("assigned", "Saved. Check the active roles");
    if (process.argv.includes("--project-team")) {
      const { workflows } = await import("./r22_workflows.mjs");
      await workflows({ page, choose, see, report });
    }
    await choose("Reviews & delivery");
    await see("terms", "Verify source and exception terms");
    await choose("Markets & partners");
    await choose("Singapore");
    await see("singapore", "SGD");
    await choose("United Kingdom");
    await see("britain", "GBP");
    await choose("Lessons");
    await see("lessons", "Review as");
    await choose("Handoff");
    await see("transfer", "Internal handoff only");
    await page.evaluate(() => {
      let text;
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async (v) => {
            text = v;
          },
          readText: async () => text,
        },
      });
    });
    await choose("Verify & copy");
    await page.waitForFunction(() =>
      document.body.innerText.includes("Copied"),
    );
    const body = await page.$eval(".r21-page pre", (el) => el.innerText);
    assert.equal(
      await page.evaluate(() => navigator.clipboard.readText()),
      body,
    );
    assert(!body.includes(title) && !body.includes(note.trim()));
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: "dark" },
    ]);
    await page.setViewport({ width: 390, height: 844 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await see("handoff-dark-mobile", "Internal handoff only");
    await page.setViewport({ width: 1440, height: 990 });
    await choose("Organisation & roles");
    await see("organisation-dark", "Presales shifts and escalation");
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: "light" },
    ]);
    await choose("+ New opportunity");
    const field = async (name, text) => {
      const node = await get('[name="' + name + '"]');
      await node.focus();
      await page.keyboard.sendCharacter(text);
    };
    const pick = async (name, match) => {
      const sel = 'select[name="' + name + '"]';
      const value = await page.waitForFunction(
        (s, m) =>
          [...(document.querySelector(s)?.options ?? [])].find(
            (x) => x.value && x.text.includes(m),
          )?.value,
        {},
        sel,
        match,
      );
      await page.select(sel, await value.jsonValue());
    };
    await pick("source", "检索服务采购意向");
    await field("client", "Meridian Training (synthetic)");
    await field("project", "Singapore service desk pilot");
    await field("why", "Manual queue reviews leave unresolved tickets.");
    await field("action", "Validate the backlog with the operations lead");
    await see("intake", "Create & open");
    await choose("Create & open");
    await page.waitForFunction(
      () =>
        document.querySelector("main h1")?.innerText ===
        "Singapore service desk pilot",
    );
    await choose("Evidence & bids");
    await button(page, "Assess needs and evidence", "summary");
    await field("question", "Does manual review slow down ticket handling?");
    await page.select(
      ".r21-page form fieldset > div:not(.r21-grid) select",
      "yes",
    );
    await pick("pain_value", "人工审核");
    await field("note-pain_value", "Operations to quantify the backlog");
    await choose("Save assessment with local experience");
    await page.waitForFunction(() =>
      document.body.innerText.includes("Evidence coverage"),
    );
    await pick("quote", "人工审核");
    await field("reason", "Review of queue delays agreed.");
    await choose("Confirm stage change");
    await page.waitForFunction(() =>
      document.querySelector(".r21-topline")?.innerText.includes("Discovery"),
    );
    await see("discovery", "Stage review");
    report.createdAndQualifiedForDiscovery = true;
    await choose("Staffing");
    await button(page, "First visit and discovery", "summary");
    const quotes = [
      "A manual check takes three days",
      "Measure the share of resolved tickets within a day",
    ];
    await field("customer_facts", quotes.join(". ") + ".");
    await field("next_action", "Confirm service desk lead and review window");
    const confirmVisit = async (text) => {
      const label = await page.waitForFunction(
        (t) =>
          [...document.querySelectorAll("label")]
            .find(
              (l) =>
                l.textContent.includes(t) &&
                l.querySelector('input[type="checkbox"]:enabled'),
            )
            ?.querySelector("input"),
        {},
        text,
      );
      await label.asElement().click();
    };
    await confirmVisit("I separated");
    await choose("Save visit and assign");
    for (const excerpt of quotes) {
      const input = await page.waitForFunction(() =>
        [...document.querySelectorAll("label")]
          .find((l) => l.textContent.includes("Exact excerpt"))
          ?.querySelector("textarea:enabled"),
      );
      await input.asElement().focus();
      await page.keyboard.sendCharacter(excerpt);
      await confirmVisit("I checked");
      await choose("Confirm excerpt");
      await page.waitForFunction(
        (x) =>
          [...document.querySelectorAll("li")].some((l) =>
            l.textContent.includes(x),
          ),
        {},
        excerpt,
      );
    }
    await see("first-visit", "Discovery complete.");
    report.visitConfirmed = true;
    await choose("Sign out");
    await page.waitForSelector("#team-account");
    assert.equal(await page.$(".r21-root"), null);
    Object.assign(report, {
      projectRoleEnforced: true,
      draftPreserved: true,
      saved: true,
      clipboardVerified: true,
      isolated: true,
      signedOut: true,
    });
  } catch (e) {
    console.log(
      "diagnostic",
      await page.evaluate(() => document.body.innerText.slice(-680)),
    );
    throw e;
  }
}
