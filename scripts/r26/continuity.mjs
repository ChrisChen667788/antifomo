import { launch, open, fixture } from "./session.mjs";
import { writeFile } from "node:fs/promises";

const browser = await launch();
const settings = { project: "visit", tool: "work", width: 1440, height: 1000 };
const log = {
  engine: "Chrome headless",
  version: browser.version(),
  synthetic: true,
  project: "visit",
  sameAccount: true,
  checks: [],
  reads: [],
  writes: [],
  shots: [],
  storage: [],
  errors: [],
};
const path =
  "/api/commercial/opportunities/" + encodeURIComponent(fixture.projects.visit);
const A = "周四约调度主管访谈，先核对夜班交接记录和异常清单。";
const B = "请现场负责人周三前提供近两周的夜班调度台账。";
const C = "补充访谈提纲并确认现场设备清单。";
let phase = "open";
const step = (name) => {
  phase = name;
};
const assert = (name, ok) => {
  if (!ok) throw new Error("check failed");
  log.checks.push(name);
};
const field = (p) => p.getByRole("textbox", { name: "下一步", exact: true });
const button = (p, name) => p.getByRole("button", { name, exact: true });
const comparison = (p) => p.locator("[data-followup-review]");
const expectedRevision = async (p) =>
  Number(
    (
      await p
        .getByRole("article")
        .filter({ has: p.getByRole("heading", { name: "当前跟进" }) })
        .locator(".r21-muted")
        .first()
        .textContent()
    ).replace("v", ""),
  );
const latest = (p) => p.getByText("已保存", { exact: true }).waitFor();
async function verifyStorage(p, where) {
  const hits = await p.evaluate(
    (markers) => {
      const contains = (contents) => markers.some((m) => contents.includes(m));
      const inStorage = (obj) =>
        Object.keys(obj).some(
          (k) => contains(k) || contains(obj.getItem(k) ?? ""),
        );
      return {
        localStorage: inStorage(window.localStorage),
        sessionStorage: inStorage(window.sessionStorage),
        historyState: contains(JSON.stringify(history.state) ?? ""),
        url: contains(decodeURIComponent(location.href)),
        cookie: contains(document.cookie),
      };
    },
    [A, B, C],
  );
  log.storage.push({ where, hits });
  if (Object.values(hits).some(Boolean)) throw new Error("storage");
}
function listen(p, tab) {
  p.on("response", (r) => {
    const url = new URL(r.url()),
      req = r.request();
    const target = url.pathname === path;
    if (req.method() === "PATCH") {
      log.writes.push({
        tab,
        status: r.status(),
        target: target ? "visit" : "unexpected",
        expectedRevision: req.postDataJSON().expected_revision,
      });
    }
    if (req.method() === "GET" && (target || url.pathname === "/api/me"))
      log.reads.push({
        tab,
        phase,
        status: r.status(),
        target: target ? "visit" : "me",
      });
  });
}
async function shot(p, name) {
  const file = "continuity-" + name + ".png";
  await p.mouse.move(2, 2);
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({ path: file });
  log.shots.push(file);
}
async function submit(p, status) {
  const [r] = await Promise.all([
    p.waitForResponse(
      (r) =>
        new URL(r.url()).pathname === path && r.request().method() === "PATCH",
    ),
    button(p, "保存下一步").click(),
  ]);
  assert(phase + " HTTP " + status, r.status() === status);
  if (status === 200) await latest(p);
}
async function review(p, remote, local) {
  const panel = comparison(p);
  await panel.waitFor();
  const texts = await panel.locator("dd").allTextContents();
  assert(
    phase + " comparison",
    texts.length === 2 && texts[0] === remote && texts[1] === local,
  );
  assert(phase + " guarded", !(await button(p, "保存下一步").count()));
}
let a, b, first, second;
try {
  first = await open(browser, "admin", settings);
  a = first.p;
  second = await open(browser, "admin", settings, first.ctx);
  b = second.p;
  assert(
    "two tabs in one context",
    a.context() === b.context() && first.ctx.pages().length === 2,
  );
  listen(a, "A");
  listen(b, "B");
  log.visibility = await Promise.all(
    [a, b].map((t) => t.evaluate(() => document.visibilityState)),
  );
  const original = await field(a).inputValue();
  const start = await expectedRevision(a);
  log.startRevision = start;
  assert(
    "same saved baseline",
    (await field(b).inputValue()) === original &&
      (await expectedRevision(b)) === start,
  );
  step("draft");
  await field(a).fill(A);
  await verifyStorage(a, "A editing");
  assert(
    "A private draft absent in B",
    (await field(b).inputValue()) === original &&
      !(await b.getByText(A).count()),
  );
  step("leave");
  await a.getByRole("button", { name: /安排售前/ }).click();
  await a.getByRole("button", { name: "刷新成员", exact: true }).waitFor();
  assert(
    "draft absent from destination",
    !(await a
      .locator("textarea")
      .evaluateAll((nodes, x) => nodes.some((n) => n.value.includes(x)), A)) &&
      !(await a.getByText(A).count()),
  );
  await verifyStorage(a, "A elsewhere");
  step("return");
  await a.goBack();
  await review(a, original, A);
  assert(
    "checked role and version",
    ["me", "visit"].every((target) =>
      log.reads.some(
        (r) => r.phase === "return" && r.target === target && r.status === 200,
      ),
    ),
  );
  await shot(a, "return");
  await button(a, "继续编辑我的草稿").click();
  await field(a).waitFor();
  await a.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  assert(
    "restore including focus, no save",
    (await field(a).inputValue()) === A && !log.writes.length,
  );
  step("B commits first");
  await field(b).fill(B);
  await submit(b, 200);
  assert(
    "A still independent",
    (await field(a).inputValue()) === A &&
      (await expectedRevision(a)) === start,
  );
  step("A stale save");
  await submit(a, 409);
  await review(a, B, A);
  await verifyStorage(a, "A conflict");
  await shot(a, "conflict");
  assert(
    "no implicit retry",
    log.writes.length === 2 &&
      log.writes.every((w) => w.expectedRevision === start),
  );
  await button(a, "继续编辑我的草稿").click();
  await field(a).waitFor();
  assert(
    "reviewed revision ready to edit",
    (await expectedRevision(a)) === start + 1 &&
      (await field(a).inputValue()) === A,
  );
  await field(b).fill(C);
  step("A reviewed save");
  await submit(a, 200);
  assert(
    "updated with reviewed revision",
    log.writes.length === 3 &&
      log.writes.at(-1).expectedRevision === start + 1 &&
      (await expectedRevision(a)) === start + 2,
  );
  step("B manual check");
  await button(b, "核对版本").click();
  await review(b, A, C);
  await verifyStorage(b, "B comparison");
  await shot(b, "manual");
  await button(b, "放弃草稿").click();
  assert(
    "discard keeps latest without writing",
    (await field(b).inputValue()) === A &&
      (await expectedRevision(b)) === start + 2 &&
      log.writes.length === 3 &&
      (await button(b, "保存下一步").isDisabled()),
  );
  step("restore synthetic content");
  await field(b).fill(original);
  await submit(b, 200);
  log.finalRevision = await expectedRevision(b);
  assert(
    "restored original text on visit only",
    (await field(b).inputValue()) === original &&
      log.finalRevision === start + 3 &&
      log.writes.every((w) => w.target === "visit"),
  );
  await verifyStorage(a, "A final");
  await verifyStorage(b, "B final");
  assert(
    "no marker in checked browser surfaces",
    log.storage.every((row) => Object.values(row.hits).every((v) => !v)),
  );
  assert("no page errors", !first.faults.length && !second.faults.length);
  log.pass = true;
} catch (e) {
  log.pass = false;
  log.errors.push({
    phase,
    kind: e.name,
    location: e.stack
      ?.split("\n")
      .find((l) => l.includes("continuity.mjs:"))
      ?.split("continuity.mjs:")[1]
      ?.replace(/[^0-9:]/g, ""),
  });
  process.exitCode = 1;
} finally {
  await browser.close();
  await writeFile("continuity.json", JSON.stringify(log, null, 2) + "\n");
  console.log(
    JSON.stringify({
      passed: log.pass,
      checks: log.checks.length,
      writes: log.writes,
      errors: log.errors,
    }),
  );
}
