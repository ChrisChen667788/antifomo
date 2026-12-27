// From the repository root, Node 22 + Python 3.11, no network.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import ts from "typescript";

const source = readFileSync(
  "src/components/commercial/r20-handoff-data.ts",
  "utf8",
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
  },
});
const { clocks, zones } = await import(
  "data:text/javascript;base64," + Buffer.from(outputText).toString("base64")
);
const dates = [
  "01-01",
  "03-08",
  "03-29",
  "04-05",
  "10-04",
  "10-25",
  "11-01",
  "12-31",
];
const samples = dates.flatMap((day) =>
  Array.from({ length: 49 }, (_, hour) =>
    new Date(
      Date.parse("2026-" + day + "T00:00:00Z") + 3600000 * (hour - 12),
    ).toISOString(),
  ),
);
const oracle = JSON.parse(
  execFileSync(
    process.env.PY || "python3.11",
    [
      "-c",
      String.raw`
import sys,json
from datetime import datetime
from zoneinfo import ZoneInfo
def fields(t):
    raw = t.strftime('%z')
    return dict(day=str(t.date()), clock=t.strftime('%H:%M'), offset="UTC"+raw[:3]+":"+raw[3:])
def compare(s,z):
    t = datetime.fromisoformat(s)
    a,b = (t.astimezone(ZoneInfo(zone)) for zone in ("Asia/Shanghai",z))
    return dict(base=fields(a),remote=fields(b),difference=(b.date()-a.date()).days)
samples,zones = json.load(sys.stdin)
print(json.dumps({z:[compare(s,z) for s in samples] for z in zones}))
`,
    ],
    {
      input: JSON.stringify([samples, Object.keys(zones)]),
      maxBuffer: 4 * 1024 * 1024,
    },
  ),
);
const coverage = {};
for (const z of Object.keys(zones)) {
  const offsets = new Set();
  samples.forEach((s, i) => {
    const value = clocks(s, z);
    assert.deepEqual(value, oracle[z][i], z + " " + s);
    offsets.add(value.remote.offset);
  });
  coverage[z] = [...offsets].sort();
}
console.log(
  JSON.stringify(
    {
      year: 2026,
      windows: dates,
      hours: samples.length,
      comparisons: samples.length * Object.keys(zones).length,
      coverage,
      sha256: createHash("sha256").update(source).digest("hex"),
    },
    null,
    2,
  ),
);
