// Only aggregate counts and viewport metrics. Never copy the fixture or its logs.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const base = resolve(process.argv[2] ?? ".");
const read = (path) => JSON.parse(readFileSync(resolve(base, path), "utf8"));
const report = read("verification.json");
const rows = read("r34/queue.json");
const tasks = read("r34/scenarios.json");
const library = read("library/checks.json");
assert.equal(library.length, 4);
const admin = read("admin/results.json");
assert.equal(admin.length, 12);
for (const engine of ["chromium", "webkit"]) {
  for (const width of [320, 390, 1440]) {
    for (const tab of ["members", "quality"]) {
      const matches = admin.filter(
        (r) => r.engine === engine && r.width === width && r.tab === tab,
      );
      assert.equal(matches.length, 1);
      assert.ok(matches[0].ok && matches[0].writes === 0);
    }
  }
}
const requireOne = (list, predicate, description) => {
  const hits = list.filter(predicate);
  assert.equal(hits.length, 1, description);
  return hits[0];
};
const shot = (prefix, width, part) => {
  const png = readFileSync(resolve(base, "r34", prefix + "-" + part + ".png"));
  assert.equal(png.readUInt32BE(0), 0x89504e47);
  assert.equal(png.readUInt32BE(16), width);
};
assert.equal(rows.length, 8);
assert.equal(tasks.length, 12);
for (const engine of ["chromium", "webkit"]) {
  assert.ok(report.icons[engine].count >= 64);
  for (const width of [320, 390, 820, 1440]) {
    const prefix = engine + "-" + width;
    const same = (r) => r.engine === engine && r.width === width;
    const q = requireOne(rows, same, prefix);
    assert.ok(
      q.keptReason && q.rows === 6 && q.standard > q.compact && q.compact > 0,
      prefix,
    );
    assert.ok(q.visible[1] >= q.visible[0]);
    for (const expected of width >= 820
      ? ["module", "activePage", "density", "densityActive"]
      : ["density", "densityActive"]) {
      const sample = requireOne(
        q.samples,
        (s) => s.name === expected,
        prefix + " " + expected,
      );
      assert.ok(
        sample.ratio >= sample.minimum,
        prefix + " " + expected + " " + sample.ratio,
      );
    }
    if (width <= 820) assert.ok(Math.min(...q.hitSize) >= 44);
    for (const part of ["standard", "compact"]) shot(prefix, width, part);
    if (width === 320 || width === 820) continue;
    assert.ok(q.outlook);
    const check = requireOne(library, same, prefix + " access");
    assert.ok(
      check.searchLabelChecks === 2 &&
        check.reads === 3 &&
        check.writes === 0 &&
        check.staleIgnored &&
        check.withdrawn,
    );
    shot(prefix, width, "outlook");
    for (const [name, parts, check] of [
      [
        "deal",
        ["coverage", "introduction"],
        "exact introduction link restored",
      ],
      ["tender", ["sources", "reader"], "filters and selection preserved"],
      ["terms", ["terms", "clause"], "exact legal control restored"],
    ]) {
      const run = requireOne(
        tasks,
        (r) => same(r) && r.scenario === name,
        prefix + " " + name,
      );
      assert.ok(run.ok && !run.failedAt && run.blockedWrites === 0);
      for (const expected of [
        check,
        "no writes attempted",
        "no browser errors",
      ])
        assert.ok(run.checks.includes(expected), prefix + " " + expected);
      for (const part of parts) shot(prefix, width, part);
    }
  }
}
report.scope =
  "R34 isolated synthetic browser runs. Counts overlap. CSS pixels, not user timing.";
report.interaction.admin = admin.length;
report.interaction.libraryAccess = library.length;
report.interaction.librarySearchSizes = library.reduce(
  (sum, row) => sum + row.searchLabelChecks, 0,
);
report.interaction.queueDensity = rows.length;
report.interaction.outlook = rows.filter((r) => r.outlook).length;
report.interaction.roundTrips = tasks.length;
report.contrastSamples = rows.flatMap((r) =>
  r.samples.map((s) => ({ engine: r.engine, width: r.width, ...s })),
);
report.queue = rows.map(
  ({ engine, width, rows, standard, compact, visible, hitSize }) => ({
    engine,
    width,
    rows,
    standard,
    compact,
    visible,
    hitSize,
  }),
);
writeFileSync(
  resolve(base, "verification.json"),
  JSON.stringify(report, null, 2) + "\n",
);
console.log("R34 queue, outlook and navigation verified", report.interaction);
