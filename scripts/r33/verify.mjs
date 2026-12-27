// Re-check a complete isolated R33 run. Only aggregate counts leave the run directory.
// Do not publish content, user names, fixture IDs, browser logs or local paths.
import assert from "node:assert/strict";
import { palette } from "./palette.mjs";
import { readFileSync, statSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const dir = resolve(process.argv[2] ?? ".");
const read = (file) => JSON.parse(readFileSync(resolve(dir, file), "utf8"));
const scenarios = (name, rows, minimum, key) => {
  assert.ok(rows.length >= minimum, name + " incomplete");
  assert.equal(new Set(rows.map(key)).size, rows.length, name + " duplicate");
  return rows;
};
const audit = scenarios("audit", read("launch/index.json"), 102, (r) => r.name);
for (const scene of audit) {
  assert.deepEqual(scene.errors, [], scene.name);
  assert.deepEqual(scene.axe, [], scene.name);
  assert.ok(scene.label?.trim(), scene.name + " missing title");
  if (!scene.name.startsWith("login"))
    assert.ok(
      !["商业工作台", "Commercial workspace"].includes(scene.label),
      scene.name,
    );
  assert.match(scene.name, /^[a-z]+(?::[a-z]+)?$/);
  const shot = resolve(dir, "launch", scene.name.replace(":", "-") + ".png");
  assert.ok(statSync(shot).size > 0, scene.name);
}
const devices = scenarios("device", read("devices.json"), 60, (r) => r.id);
for (const r of devices) {
  assert.ok(
    !r.error &&
      r.hasTitle &&
      r.motion === "auto" &&
      r.tab !== false &&
      r.viewport >= r.scroll,
    r.id,
  );
  for (const k of [
    "issues",
    "outside",
    "overlaps",
    "small",
    "unnamed",
    "axe",
    "faults",
  ])
    assert.ok(!r[k]?.length, r.id + " " + k);
}
const scenes = scenarios("touch", read("targets.json"), 20, (r) =>
  [r.engine, r.width, r.page].join("/"),
);
assert.ok(scenes.every((r) => r.fits && !r.faults.length));
const targets = scenes.flatMap((r) => r.metrics);
assert.ok(targets.length >= 52);
for (const t of targets) {
  assert.ok(
    ["control", "label"].includes(t.target) &&
      t.reachable &&
      !t.clips &&
      (!t.field || t.font >= 16),
    t.key,
  );
}
const controls = targets.filter((t) => t.target === "control").length;
const icons = {},
  reachability = {};
const overflow = audit
  .filter((r) => r.over.length)
  .map((r) => r.name)
  .sort();
for (const engine of ["chromium", "webkit"]) {
  const table = read("glyphs/glyphs-" + engine + ".json");
  assert.deepEqual(table.errors, []);
  assert.deepEqual(table.bad, []);
  assert.equal(table.data.length, table.iconCount * table.sizes.length);
  assert.equal(
    new Set(table.data.map((d) => d.symbol + "/" + d.size)).size,
    table.data.length,
  );
  icons[engine] = {
    count: table.iconCount,
    sizes: table.sizes,
    rendered: table.data.length,
    minimumClearance: Math.min(...table.data.map((d) => d.clearance)),
  };
  const bounds = read(
    engine === "webkit" ? "bounds-webkit.json" : "bounds.json",
  );
  assert.deepEqual(bounds.map((r) => r.scene).sort(), overflow);
  for (const r of bounds) {
    assert.ok(!r.writes && !r.faults && r.fit, r.scene);
    assert.ok(
      r.rows.every((el) => el.tab && el.visible && el.scroll),
      r.scene,
    );
  }
  reachability[engine] = bounds.flatMap((r) => r.rows).length;
}
const byWidth = (r) => [r.engine, r.width].join("/");
const activity = scenarios(
  "continuity",
  read("continuity/summary.json"),
  4,
  (r) => r.engine + "/" + r.tab,
);
const org = scenarios(
  "organization",
  read("org-ui/results.json"),
  12,
  (r) => byWidth(r) + "/" + r.role,
);
const long = scenarios(
  "long",
  read("long-ui.json").runs,
  12,
  (r) => byWidth(r) + "/" + r.tool,
);
const flow = scenarios("filter", read("flow/checks.json"), 12, (r) => r.id);
const tender = scenarios("tender", read("tender-ui.json"), 4, byWidth);
const scaled = scenarios("text resize", read("tender-large.json"), 4, byWidth);
assert.ok(
  activity.every(
    (r) =>
      r.checks.includes("no project writes") &&
      r.checks.includes("no browser errors"),
  ),
);
assert.ok(long.every((r) => r.ok && !r.blockedWrites));
assert.ok(
  flow.every(
    (r) =>
      !r.error &&
      r.checks.includes("no writes") &&
      r.checks.includes("no page errors"),
  ),
);
assert.ok(tender.every((r) => r.pass && !r.writes && !r.faults.length));
for (const run of scaled) {
  assert.ok(run.pass, byWidth(run));
  for (const name of ["title", "detail", "back", "jump", "return"]) {
    const m = run.shots.find((s) => s.name === name);
    assert.ok(
      m?.focused && m.centerVisible && m.width === m.pageWidth,
      byWidth(run) + "/" + name,
    );
  }
}
const report = {
  scope: "R33 synthetic browser tests only. Counts overlap.",
  audit: {
    states: audit.length,
    axeTags: ["wcag2a", "wcag2aa", "wcag21aa"],
    reportedViolations: 0,
    pageErrors: 0,
    localScrollStates: overflow.length,
    reachableElements: reachability,
  },
  touch: {
    sampled: targets.length,
    controls,
    associatedLabels: targets.length - controls,
    undersized: 0,
  },
  devices: {
    states: devices.length,
    textScale2x: devices.filter((d) => d.factor === 2).length,
    coarse: devices.filter((d) => d.coarse).length,
    forced: devices.filter((d) => d.forced).length,
  },
  icons,
  sourceTokenContrast: palette,
  interaction: {
    continuity: activity.length,
    roleViews: org.length,
    filter: flow.length,
    customerAndReview: long.length,
    tender: tender.length,
    tenderTextScale2x: scaled.length,
  },
};
const json = JSON.stringify(report, null, 2) + "\n";
writeFileSync(resolve(dir, "verification.json"), json);
console.log(json);
