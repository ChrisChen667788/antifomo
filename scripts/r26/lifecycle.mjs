import { open, launch, fixture } from "./session.mjs";
import fs from "node:fs";
const report = {
  checks: [],
  events: [],
  writes: 0,
  errors: [],
  engine: "chromium",
};
const assert = (name, ok) => {
  if (!ok) throw Error(name);
  report.checks.push(name);
};
const b = await launch();
try {
  const { p, ctx, faults } = await open(b, "admin", {
    project: "risk",
    tool: "work",
  });
  report.mode = "synthetic visibilitychange and accelerated clock";
  await p.exposeFunction("recordVisibility", (state) =>
    report.events.push(state),
  );
  await p.evaluate(() =>
    document.addEventListener("visibilitychange", () =>
      window.recordVisibility(document.visibilityState),
    ),
  );
  p.on("request", (r) => {
    if (["PATCH", "PUT", "POST", "DELETE"].includes(r.method()))
      report.writes++;
  });
  const field = p.getByRole("textbox", { name: "下一步", exact: true });
  const btn = (name) => p.getByRole("button", { name, exact: true });
  const marker = "演练记录，周三复核数据范围与责任人";
  const initial = await field.inputValue();
  await field.fill(marker);
  const change = async (hidden) =>
    p.evaluate((hidden) => {
      Object.defineProperty(document, "hidden", {
        configurable: true,
        value: hidden,
      });
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: hidden ? "hidden" : "visible",
      });
      document.dispatchEvent(new Event("visibilitychange"));
    }, hidden);
  const cycle = async (minutes = 0) => {
    await change(true);
    await p.waitForTimeout(180);
    assert(
      "hidden tab conceals text " + minutes,
      !(await field.isVisible()) &&
        !(await p.locator("body").innerText()).includes(marker),
    );
    if (minutes) await p.clock.fastForward(minutes * 60 * 1000);
    await change(false);
    await p.waitForTimeout(320);
  };
  await cycle();
  assert(
    "simulated visibility cycle",
    report.events.includes("hidden") && report.events.at(-1) === "visible",
  );
  const review = p.locator("[data-followup-review]");
  await review.waitFor();
  assert(
    "draft survives tab switch",
    (await review.innerText()).includes(marker),
  );
  await btn("继续编辑我的草稿").click();
  assert(
    "no duplicate write",
    (await field.inputValue()) === marker && !report.writes,
  );
  const project = "**/api/commercial/opportunities/" + fixture.projects.risk;
  const interrupted = (route) => route.abort("failed");
  await p.route(project, interrupted);
  await btn("核对版本").click();
  await btn("重试核对").waitFor();
  assert(
    "interrupted check hides contents",
    !(await field.isVisible()) &&
      !(await p.locator("body").innerText()).includes(marker),
  );
  await p.unroute(project, interrupted);
  await btn("重试核对").click();
  await review.waitFor();
  assert(
    "explicit retry retains private draft",
    (await review.innerText()).includes(marker),
  );
  await btn("继续编辑我的草稿").click();
  await p.clock.install();
  await cycle(31);
  await field.waitFor();
  assert(
    "expired draft removed after background timeout",
    (await field.inputValue()) === initial,
  );
  assert("zero automatic mutations", report.writes === 0);
  assert("no page errors", !faults.length);
  await ctx.close();
} catch (e) {
  report.errors.push(e.message.split("\n")[0].slice(0, 130));
  process.exitCode = 1;
} finally {
  await b.close();
  fs.writeFileSync("lifecycle.json", JSON.stringify(report, null, 2));
  console.log(report);
}
