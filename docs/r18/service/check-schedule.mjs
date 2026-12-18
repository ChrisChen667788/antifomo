// Independent oracle. Enumerate complete paths, then compare every task's timing.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import ts from "typescript";

const source = readFileSync(
  new URL("../../../src/components/commercial/r18-plan.ts", import.meta.url),
  "utf8",
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
  },
});
const { schedule } = await import(
  "data:text/javascript;base64," + Buffer.from(outputText).toString("base64")
);
let state = 2182;
function random(n) {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
  return Math.floor((state / 2 ** 32) * n);
}
const result = {
  seed: state,
  source_sha256: createHash("sha256").update(source).digest("hex"),
  graphs: 0,
  tasks: 0,
  paths: 0,
  cycles: 0,
  over_parallel: 0,
};
for (let trial = 0; trial < 4096; trial++) {
  const tasks = [];
  const size = 1 + random(11);
  for (let i = 0; i < size; i++) {
    tasks.push({
      id: String(i),
      days: random(9),
      before: tasks.filter(() => random(4) === 0).map((t) => t.id),
    });
  }
  const paths = [];
  function visit(chain) {
    const next = tasks.filter((t) => t.before.includes(chain.at(-1).id));
    if (next.length) for (const row of next) visit([...chain, row]);
    else paths.push({ chain, days: chain.reduce((sum, t) => sum + t.days, 0) });
  }
  for (const task of tasks) if (!task.before.length) visit([task]);
  const days = Math.max(...paths.map((p) => p.days));
  const shuffled = tasks.slice();
  for (let i = shuffled.length - 1; i > 0; i--) {
    const j = random(i + 1);
    [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
  }
  const actual = schedule(shuffled);
  assert.equal(actual.days, days);
  assert.equal(actual.windows.length, tasks.length);
  for (const t of tasks) {
    const relevant = paths.filter((p) => p.chain.includes(t));
    const start = Math.max(
      ...relevant.map((p) =>
        p.chain
          .slice(0, p.chain.indexOf(t))
          .reduce((total, r) => total + r.days, 0),
      ),
    );
    const slack = days - Math.max(...relevant.map((p) => p.days));
    assert.deepEqual(
      actual.windows.find((w) => w.id === t.id),
      { id: t.id, start, finish: start + t.days, slack },
    );
  }
  result.tasks += size;
  result.paths += paths.length;
  result.graphs++;
  if (days > Math.max(...tasks.map((t) => t.days))) result.over_parallel++;
  if (size >= 2) {
    tasks[0].before.push("1");
    if (!tasks[1].before.includes("0")) tasks[1].before.push("0");
    assert.match(schedule(shuffled).error, /循环依赖/);
    result.cycles++;
  }
}
console.log(JSON.stringify(result, null, 2));
