// Validate the cross-page task log and its paired, original browser captures.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, statSync } from "node:fs";
import { resolve } from "node:path";

const dir = resolve(process.argv[2] || ".");
const load = (f) => JSON.parse(readFileSync(resolve(dir, f), "utf8"));
const tasks = load("r40/checks.json");
assert.equal(tasks.length, 20);
const captures = new Set(),
  reading = [],
  navigation = [];
for (const engine of ["chromium", "webkit"]) {
  for (const [task, min, images] of [
    ["plan", 12, 4],
    ["lookup", 13, 0],
    ["tender", 6, 1],
    ["queue", 5, 2],
    ["language", 4, 1],
  ]) {
    for (const width of task === "language" ? [320, 844] : [390, 1440]) {
      const pair = tasks.filter(
        (r) => r.engine === engine && r.task === task && r.width === width,
      );
      const key = engine + "-" + width + "-" + task;
      assert.equal(pair.length, 1, key);
      const [r] = pair;
      assert.ok(r.ok && r.writes === 0 && r.checks.length >= min, key);
      assert.equal(r.shots.length, images, key);
      for (const file of r.shots) {
        assert.ok(file.startsWith(key + "-") && /^[a-z0-9-]+\.png$/.test(file));
        assert.ok(
          !captures.has(file) && statSync(resolve(dir, "r40", file)).size > 0,
        );
        captures.add(file);
      }
      if (task === "plan") {
        assert.ok(r.all > r.actions && r.actions > 0);
        reading.push({ engine, width, all: r.all, actions: r.actions });
      }
      if (task === "language") assert.equal(r.targets, 5);
      if (task === "queue") {
        assert.equal(r.reads, 2, key);
        // Desktop omits the unavailable counter, mobile explicitly labels it.
        if (width === 390)
          assert.ok(
            r.unknownCount,
            key + " must not show zero for an unavailable list",
          );
      }
      if (task === "lookup") {
        assert.equal(r.trials.length, 3, key);
        assert.equal(new Set(r.trials.map((t) => t.id)).size, 3);
        for (const t of r.trials) {
          assert.ok(
            t.returned && t.count === 1 && t.exact && t.focused,
            key + " focus restoration",
          );
        }
        navigation.push({
          engine,
          width,
          initial: r.initial,
          restored: r.trials.length,
        });
      }
    }
  }
}
assert.equal(captures.size, 32);
if (process.argv[3] === "--tasks-only") {
  console.log("R40 task groups verified", tasks.length);
  process.exit(0);
}
const long = load("long-ui.json").runs;
const report = load("verification.json");
assert.equal(report.audit.states, 102);
assert.equal(report.interaction.libraryAccess, 4);
const pending = long.filter(
  (r) =>
    r.tool === "terms" && r.ok && r.checks.includes("outstanding reviews only"),
);
assert.equal(pending.length, 6);
report.scope =
  "R35–R40 • Isolated synthetic browser tests. Units overlap. No production or human trials.";
report.review = {
  taskGroups: tasks.length,
  reading,
  navigation,
  mixedApprovals: pending.length,
  originalScreens: captures.size,
};
writeFileSync(
  resolve(dir, "verification.json"),
  JSON.stringify(report, null, 2) + "\n",
);
console.log("R40 verified", report.review);
