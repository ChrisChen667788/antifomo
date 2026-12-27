// Compare two independent R26 builds without copying any fixture or session.
import assert from "node:assert/strict";
import { readFileSync, statSync, writeFileSync, mkdirSync } from "node:fs";
import { resolve, join } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
const args = process.argv.slice(2);
const modern = args.at(-1) === "--r48";
if (modern) args.pop();
assert.ok(args.length === 3, "compare.mjs R40 R44 REPORT_DIR");
const [base, current, out] = args.map((x) => resolve(x));
const read = (dir, file) => JSON.parse(readFileSync(join(dir, file), "utf8"));
const dump = (name, value) =>
  writeFileSync(join(out, name), JSON.stringify(value, null, 2) + "\n");
const unique = (rows, n, key) => {
  assert.equal(rows.length, n);
  assert.equal(new Set(rows.map(key)).size, n);
  return rows;
};
function capture(dir, f) {
  assert.match(f, /^(?:reading\/|viewport\/|form-)[a-z0-9-]+\.png$/);
  assert.ok(statSync(join(dir, f)).size > 1000);
}
const key = (r) => [r.engine, r.width, r.en ?? r.lang === "en"].join("-");
function collect(dir, version) {
  const reading = read(dir, "reading/checks.json"),
    forms = read(dir, "form.json");
  assert.equal(reading.version, version);
  assert.equal(forms.version, version);
  for (const r of unique(reading.runs, 12, key)) {
    assert.ok(
      r.ok && r.writes === 0 && r.full.mode === "all" && r.full.over <= 1,
    );
    assert.deepEqual(
      ["people", "roles", "actions", "checks", "sourceCount"].map(
        (k) => r.full[k],
      ),
      [6, 6, 3, 3, 6],
    );
    assert.equal(r.trials.length, 2);
    assert.equal(r.shots.length, 5);
    if (version !== "R40") assert.ok(r.priorityFocus && r.priorityVisible);
    r.shots.forEach((f) => capture(dir, f));
  }
  for (const r of unique(forms.runs, 8, key)) {
    assert.ok(
      r.ok && r.writes === 0 && r.trials.every((t) => t.focused && t.onScreen),
    );
    assert.deepEqual(
      r.trials.map((t) => t.key),
      ["quote_ref", "payment", "quote"],
    );
    assert.equal(r.shots.length, 3);
    r.shots.forEach((f) => capture(dir, f));
  }
  return { reading: reading.runs, forms: forms.runs };
}
const oldKey = modern ? "R44" : "R40";
const newKey = modern ? "R48" : "R44";
const prev = collect(base, oldKey), next = collect(current, newKey);
const pairs = next.reading
  .map((after) => {
    const before = prev.reading.find((p) => key(p) === key(after));
    const a = before.full.height,
      b = after.full.height;
    assert.ok(a >= b, "review height regression at " + key(after));
    if (modern && after.width === 320) {
      assert.ok(b <= 6 * 844, "review full plan longer than six screens at " + key(after));
    }
    return {
      engine: after.engine,
      width: after.width,
      lang: after.en ? "en" : "zh",
      before: a,
      after: b,
      savedPx: a - b,
      percent: Number(((100 * (a - b)) / a).toFixed(1)),
    };
  })
  .sort(
    (a, b) =>
      a.width - b.width ||
      a.engine.localeCompare(b.engine) ||
      a.lang.localeCompare(b.lang),
  );
const viewport = unique(read(current, "viewport/checks.json"), 4, (r) =>
  [r.engine, r.en].join("-"),
);
for (const r of viewport) {
  assert.ok(
    r.ok &&
      r.writes === 0 &&
      r.accessibleSelection &&
      r.scaled.pageOver <= 1 &&
      r.scaled.over.length === 0,
  );
  assert.equal(r.states.length, 3);
  for (const tag of ["320", "390", "844", "large"])
    capture(
      current,
      "viewport/" + r.engine + "-" + (r.en ? "en" : "zh") + "-" + tag + ".png",
    );
}
const targets = unique(read(current, "targets.json"), 20, (r) =>
  [r.engine, r.width, r.page].join("-"),
);
assert.ok(targets.every((t) => t.fits && !t.faults.length));
const hits = targets.flatMap((t) => t.metrics);
assert.ok(
  hits.length >= 52 &&
    hits.every((t) => t.reachable && !t.clips && (!t.field || t.font >= 16)),
);
const long = read(current, "long-ui.json").runs;
assert.ok(long.length === 12 && long.every((r) => r.ok));
const launch = unique(read(current, "launch/index.json"), 102, (r) => r.name);
for (const r of launch) {
  assert.deepEqual(r.errors, [], r.name);
  assert.deepEqual(r.axe, [], r.name);
}
execFileSync(process.execPath, [
  fileURLToPath(new URL("../r40/verify.mjs", import.meta.url)),
  current,
  "--tasks-only",
]);
const rehearsal = read(current, "roles/checks.json");
assert.equal(rehearsal.kind, "synthetic-ui-only");
const roles = unique(rehearsal.runs, 8, (r) => r.key);
for (const task of roles) {
  assert.ok(
    task.ok &&
      task.blockedWrites === 0 &&
      task.actions.every((a) => a.completed),
  );
  assert.ok(task.checks.length > 0 && task.ms >= 0);
}
assert.equal(new Set(roles.map((r) => r.role)).size, 4);
const reference = read(base,"roles/checks.json");
assert.equal(reference.kind, "synthetic-ui-only");
const controls = unique(reference.runs,8,r=>r.key);
for(const trial of controls){
  const paired = roles.find(r=>r.key===trial.key);
  assert.ok(trial.ok && trial.blockedWrites===0 && trial.actions.every(a=>a.completed));
  assert.deepEqual(trial.checks,paired.checks);
  assert.equal(trial.user,paired.user);
  assert.ok(trial.ms>=0);
}
if (modern) {
  const byLocale = (r) => [r.engine, r.en].join("-");
  const layouts = unique(read(current, "layout/checks.json").runs, 4, byLocale);
  const chapters = unique(read(current, "chapters.json"), 4, byLocale);
  for (const trial of layouts) {
    assert.ok(trial.ok && trial.writes === 0 && trial.states.length === 8);
    assert.deepEqual(trial.states.map(s=>s.label), ["initial","focus","narrow","resized","compare","restored","kept-collapsed","reopened"]);
    assert.ok(trial.states.every(s => s.overflow <= 1));
    assert.equal(trial.shots.length, 4);
  }
  for (const trial of chapters) {
    assert.ok(trial.ok && trial.writes === 0 && trial.hits === 47);
    assert.deepEqual(trial.path, ["decision","contacts","steps","contacts","steps","outlook","all"]);
  }
}
const overview = {
  scope:
    "Isolated synthetic work only. Automated milliseconds include browser scheduling. No human results.",
  roles: roles.length,
  checkpoints: roles.reduce((count, task) => count + task.checks.length, 0),
  pairs,
  viewport: viewport.length,
  targets: hits.length,
  long: long.length,
  launch: launch.length,
  checks: read(current, "r40/checks.json").length,
  priorityFocus: [prev, next].map(
    (v) => v.reading.filter((r) => r.priorityFocus && r.priorityVisible).length,
  ),
};
mkdirSync(out, { recursive: true });
dump("comparison.json", overview);
dump("trials.json", { [oldKey]: prev, [newKey]: next, viewport });
console.log(
  "paired reading, forms, viewport and regression verified",
  pairs.length,
);

dump("rehearsal.json", {[oldKey]:reference, [newKey]:rehearsal});
