// Independently reconstruct a per-person resource ledger from the workbench's assignments.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import ts from "typescript";

const input = {};
function compile(file, dep) {
  const text = readFileSync(
    new URL("../../../src/components/commercial/" + file, import.meta.url),
    "utf8",
  );
  input[file] = createHash("sha256").update(text).digest("hex");
  const { outputText } = ts.transpileModule(text, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
    },
  });
  return (
    "data:text/javascript;base64," +
    Buffer.from(
      dep ? outputText.replace("./r18-plan", dep) : outputText,
    ).toString("base64")
  );
}
const { level } = await import(compile("r19-level.ts", compile("r18-plan.ts")));
let seed = 2432;
const stats = {
  seed,
  input,
  calendars: 0,
  tasks: 0,
  slots: 0,
  minutes: 0,
  shared_penalty: 0,
  priority_wins: 0,
  input_wins: 0,
};
function rand(n) {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
  return Math.floor((seed / 4294967296) * n);
}
const day = 86400000,
  iso = (t) => new Date(t).toISOString().slice(0, 10);
for (let k = 0; k < 1000; k++) {
  const base = Date.UTC(2027, 0, 1) + day * rand(850);
  const week = [1, 2, 3, 4, ...(k % 3 ? [5] : []), ...(k % 7 === 0 ? [0] : [])];
  const people = 1 + rand(4);
  const daily = new Map(
    Array.from({ length: people }, (_, i) => ["m" + i, 3 + rand(29) * 0.25]),
  );
  const jobs = [];
  const n = people + rand(22);
  for (let j = 0; j < n; j++) {
    const owner = "m" + (j < people ? j : rand(people));
    const before = jobs.filter(() => rand(8) === 0).map((x) => x.id);
    jobs.push({
      id: String(j),
      title: "job" + j,
      owner,
      before,
      days: rand(6),
      effort: rand(23) / 8,
    });
  }
  const exceptions = Array.from({ length: 12 }, (_, i) => ({
    owner: "m" + rand(people),
    day: iso(base + day * (1 + i * 2)),
    hours: i % 3 ? rand(39) / 4 : 0,
  }));
  const run = level(jobs, { week, daily, anchor: iso(base), exceptions });
  assert(!run.error, run.error);
  assert.equal(run.days, Math.min(run.inputDays, run.priorityDays));
  assert.equal(run.deadline, iso(base + run.days * day));
  assert(run.days >= run.floor && run.days >= run.freeDays);
  const placed = new Map(run.placements.map((x) => [x.id, x]));
  assert.equal(placed.size, n);
  const used = new Map();
  let last = 0;
  for (const job of jobs) {
    const p = placed.get(job.id);
    const ready = Math.max(0, ...job.before.map((id) => placed.get(id).finish));
    assert.equal(p.ready, ready);
    const slots = run.slots.filter((s) => s.job === job.id);
    let sum = 0,
      finish = ready + job.days;
    for (const slot of slots) {
      assert.equal(job.owner, slot.owner);
      const offset = (Date.parse(slot.day) - base) / day;
      assert(
        offset > ready && slot.minutes > 0 && Number.isInteger(slot.minutes),
      );
      const hours =
        exceptions.find((x) => x.day === slot.day && x.owner === job.owner)
          ?.hours ??
        (week.includes(new Date(slot.day).getUTCDay())
          ? daily.get(job.owner)
          : 0);
      const key = slot.day + job.owner;
      used.set(key, (used.get(key) || 0) + slot.minutes);
      assert.equal(hours * 60, slot.capacity);
      assert(used.get(key) <= hours * 60);
      sum += slot.minutes;
      finish = Math.max(finish, offset);
    }
    assert.equal(sum, job.effort * 480);
    assert.equal(finish, p.finish);
    last = Math.max(last, finish);
    stats.minutes += sum;
    stats.slots += slots.length;
  }
  assert.equal(last, run.days);
  stats.calendars++;
  stats.tasks += n;
  stats.shared_penalty += Number(run.days > run.freeDays);
  stats.priority_wins += Number(run.priorityDays < run.inputDays);
  stats.input_wins += Number(run.priorityDays > run.inputDays);
}
console.log(JSON.stringify(stats, null, 2));
