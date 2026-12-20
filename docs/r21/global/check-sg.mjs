// Run from the repository root with Node 22. All records are synthetic.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import ts from "typescript";

const file = "src/components/commercial/r20-handoff-data.ts";
const source = readFileSync(file, "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
  },
});
const { clocks, handoff } = await import(
  "data:text/javascript;base64," + Buffer.from(outputText).toString("base64")
);

const zone = "Asia/Singapore";
const hidden = "SYNTH_PRIVATE_492";
const opp = {
  stage: "proposal",
  revision: 10,
  deadline: "2028-02-29T15:59:59Z",
  owner: hidden,
  title: hidden,
  account_name: hidden,
  next_action: hidden,
};
const lot = {
  package_key: "第2包",
  bid_revision: 9,
  deadline: "2028-02-29T16:00:00Z",
  deadline_status: "upcoming",
  rows: [{ state: "ok", evidence: hidden }],
  blockers: [],
  decision_current: false,
  terminated: false,
  note: hidden,
};
const cases = [];
function add(name, group, expect, options = {}) {
  cases.push({ name, group, expect, ...options });
}
const follow = "Internal follow-up only";
const verify = "Verify submission conditions";
const date = "2028-03-01 00:00 UTC+08:00";
for (const stage of [
  "lead",
  "discovery",
  "qualified",
  "solution",
  "proposal",
]) {
  add(stage, "internal", follow, {
    opp: { stage },
    stamp: "2028-02-29 23:59:59 UTC+08:00",
  });
}
add("year-end", "internal", follow, {
  opp: { deadline: "2027-12-31T23:30:00-05:00" },
  stamp: "2028-01-01 12:30 UTC+08:00",
});
add("subsecond", "internal", follow, {
  opp: { deadline: "2028-10-03T17:14:05.120030+08:00" },
  stamp: "2028-10-03 17:14:05.12003 UTC+08:00",
});
add("unknown stage", "internal", "Stage unverified", {
  opp: { stage: hidden, revision: -4 },
  stamp: "2028-02-29 23:59:59 UTC+08:00",
});

function bid(name, expect, patch = {}, extra = {}) {
  add(name, "lot", expect, { lot: patch, stamp: date, ...extra });
}
function decision(outcome, current = true) {
  return {
    decision_current: current,
    decision: { data: { outcome, note: hidden } },
  };
}
bid("deadline", verify);
bid("approved", verify, decision("approve"));
bid("stale decline", verify, decision("decline", false));
bid("hold", "Decision on hold", decision("hold"));
bid("eligibility", "Recheck the failed eligibility", {
  rows: [{ state: "failed", text: hidden }],
  blockers: [hidden],
});
bid("missing proof", "Check missing evidence", {
  rows: [{ state: "gap", text: hidden }],
});
bid("amendment", "Check missing evidence", { blockers: [hidden] });
bid("non-numeric lot", "Confirm lot reference", { package_key: hidden });
bid("ambiguous lot", "Confirm lot reference", {}, { duplicate: true });
bid("number preserved", "Lot 0007", { package_key: "0007" });
bid("same instant", "Lot submission deadline", {
  deadline: "2028-02-29T22:00:00+06:00",
});

for (const [name, patch, reason] of [
  ["withdrawn", { terminated: true }, "Lot terminated"],
  [
    "withdrawal precedence",
    { terminated: true, deadline_status: "ended", ...decision("hold") },
    "Lot terminated",
  ],
  ["ended", { deadline_status: "ended" }, "Submission closed"],
  ["decline", decision("decline"), "No bid on this lot"],
  [
    "pending time",
    { deadline_status: "pending" },
    "Submission time unconfirmed",
  ],
])
  add(name, "suppressed", reason, { lot: patch });
for (const stage of ["won", "lost"]) {
  add(stage, "suppressed", "Opportunity closed", { opp: { stage } });
  add(stage + " lot", "suppressed", "Opportunity closed", {
    opp: { stage },
    lot: { terminated: true },
  });
}
for (const value of [
  null,
  "",
  "2028-02-29",
  "2028-02-29T23:59",
  "2027-02-29T00:00Z",
  "2028-01-01T25:00Z",
  "2028-01-01T01:00-00:00",
  "2028-02-28T21:00+15:00",
  hidden,
]) {
  add("invalid " + cases.length, "invalid", "Time unverified", {
    lot: { deadline: value },
  });
}
const totals = {};
let views = 0,
  checked = 0;
for (const c of cases) {
  totals[c.group] = (totals[c.group] || 0) + 1;
  const record = { ...opp, ...c.opp };
  const lots = c.lot ? [{ ...lot, ...c.lot }] : [];
  if (c.duplicate) lots.push({ ...lot, package_key: "02" });
  const instant = lots.length ? lots[0].deadline : record.deadline;
  const direct = clocks(instant, zone);
  if (c.group === "invalid") assert.equal(direct, null, c.name);
  for (const lang of ["en", "zh", "both"]) {
    const result = handoff(record, lots, lots.length ? 0 : null, zone, lang);
    assert.ok(result, c.name);
    assert.ok(!result.text.includes(hidden), c.name);
    if (lang !== "zh") {
      assert.ok(result.text.includes("Internal handoff only"), c.name);
      assert.ok(result.text.includes(c.expect), c.name);
      assert.equal(
        result.text.includes(follow),
        c.group === "internal",
        c.name,
      );
      if (c.group === "lot")
        assert.ok(result.text.includes("Lot submission deadline"), c.name);
    }
    if (lang !== "en") {
      assert.ok(result.text.includes("仅供内部交接"), c.name);
      if (c.group === "internal")
        assert.ok(result.text.includes("内部跟进时间，非截标时间"), c.name);
      if (c.group === "lot")
        assert.ok(result.text.includes("标包递交时点"), c.name);
      if (c.group === "invalid")
        assert.ok(result.text.includes("缺少可换算的完整时间"), c.name);
    }
    if (lang === "en")
      assert.doesNotMatch(result.text, /\p{Script=Han}/u, c.name);
    if (lang === "zh")
      assert.doesNotMatch(
        result.text,
        /Internal|Opportunity|Singapore|Lot/,
        c.name,
      );
    if (c.stamp) {
      assert.equal(result.pair.difference, 0, c.name);
      assert.deepEqual(result.pair, direct, c.name);
      assert.deepEqual(direct.base, direct.remote, c.name);
      assert.equal(result.text.split(c.stamp).length, 3, c.name);
      checked++;
    } else {
      assert.equal(result.pair, null, c.name);
      assert.doesNotMatch(result.text, /UTC|2028-/, c.name);
    }
    views++;
  }
}
assert.equal(handoff(opp, [lot], 2, zone, "both"), null);
assert.equal(handoff(opp, [lot], 0, "Invalid/Zone", "both"), null);
console.log(
  JSON.stringify(
    {
      source: file,
      sha256: createHash("sha256").update(source).digest("hex"),
      zone,
      languages: ["zh", "en", "both"],
      synthetic_scenarios: cases.length,
      by_type: totals,
      checked_views: views,
      views_with_checked_timestamps: checked,
      views_without_timestamps: views - checked,
      private_marker_leaks: 0,
      rejected_invalid_selections: 2,
      scope:
        "Offline handoff formatting and risk prompts with synthetic records. No live team, browser or procurement activity.",
    },
    null,
    2,
  ),
);
