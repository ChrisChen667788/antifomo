import { calendarEnd, schedule, type Task } from "./r18-plan";

export type Job = Task & { owner: string; effort?: number; title: string };
export type Allocation = { owner: string; day: string; hours: number };
export type Calendar = {
  anchor: string;
  week: number[];
  daily: Map<string, number>;
  exceptions: Allocation[];
};
export type Slot = {
  day: string;
  job: string;
  owner: string;
  minutes: number;
  capacity: number;
};
type Placement = {
  id: string;
  ready: number;
  start: number;
  finish: number;
  wait: number;
  conflict: number;
  effort: number;
};
type Pass = { days: number; rows: Placement[]; slots: Slot[] };
export type Result = {
  days: number;
  floor: number;
  deadline: string;
  priorityDays: number;
  inputDays: number;
  freeDays: number;
  placements: Placement[];
  slots: Slot[];
  owners: {
    owner: string;
    minutes: number;
    available: number;
    bottleneck: number;
  }[];
  method: string;
};
const horizon = 730;
const validHour = (h: number) =>
  Number.isFinite(h) && h >= 0 && h <= 24 && Number.isInteger(h * 4);
export function level(
  jobs: Job[],
  calendar: Calendar,
): Result | { error: string } {
  const baseline = schedule(jobs);
  if ("error" in baseline) return { error: baseline.error };
  if (jobs.length > 120) return { error: "超过 120 项，请分批试算" };
  const { anchor, week, daily, exceptions } = calendar;
  if (!calendarEnd(anchor, 0)) return { error: "先填写原交付日" };
  if (!week.length || week.some((d) => !Number.isInteger(d) || d < 0 || d > 6))
    return { error: "至少选择一个正常工作日" };
  if (baseline.days > horizon)
    return { error: "单次最多推演 730 天，请拆分阶段" };
  const byId = new Map(jobs.map((j) => [j.id, j]));
  const people = new Set(jobs.map((j) => j.owner));
  const work = new Map<string, number>();
  for (const j of jobs) {
    if (!j.owner || !daily.has(j.owner))
      return { error: "请为每项变更选择当前可用的成员" };
    if (!validHour(daily.get(j.owner)!))
      return { error: "每天可用量按 0.25 小时填写，范围 0 至 24 小时" };
    if (
      j.effort == null ||
      !Number.isFinite(j.effort) ||
      j.effort < 0 ||
      j.effort > horizon * 3
    )
      return { error: "人日未知或超出试算范围，请核对变更单" };
    // Hours are measured here in minutes. Each positive fraction uses a full minute.
    work.set(
      j.id,
      j.effort === 0
        ? 0
        : Math.max(1, Math.ceil(Number((j.effort * 480).toFixed(8)))),
    );
  }
  const available = new Map<string, number[]>();
  const dates = [anchor];
  for (let d = 1; d <= horizon; d++) {
    const ymd = calendarEnd(anchor, d);
    if (!ymd) break;
    dates.push(ymd);
  }
  const working = dates.map((day) =>
    week.includes(new Date(day + "T00:00:00Z").getUTCDay()),
  );
  for (const owner of people)
    available.set(
      owner,
      dates.map((_, d) => (d && working[d] ? daily.get(owner)! * 60 : 0)),
    );
  const seen = new Set<string>();
  for (const entry of exceptions) {
    const index = dates.indexOf(entry.day);
    if (index <= 0 || !validHour(entry.hours) || !people.has(entry.owner))
      return {
        error:
          "特例须选本组人员和起算后 730 天以内的日期，工时按 0.25 小时填写",
      };
    const marker = JSON.stringify([entry.owner, index]);
    if (seen.has(marker)) return { error: "同一人同一天只能设置一次可用量" };
    seen.add(marker);
    available.get(entry.owner)![index] = entry.hours * 60;
  }
  const slack = new Map(baseline.windows.map((w) => [w.id, w.slack]));
  function run(priority: boolean, sharing: boolean): Pass | undefined {
    const finish = new Map<string, number>();
    const used = new Map<string, number[]>();
    const slots: Slot[] = [],
      rows: Placement[] = [];
    while (rows.length < jobs.length) {
      const ready = jobs.filter(
        (t) => !finish.has(t.id) && t.before.every((id) => finish.has(id)),
      );
      if (priority) ready.sort((a, b) => slack.get(a.id)! - slack.get(b.id)!);
      const task = ready[0],
        { id, owner } = task;
      const earliest = task.before.reduce(
        (v, key) => Math.max(v, finish.get(key)!),
        0,
      );
      const capacity = available.get(owner)!;
      if (!used.has(owner))
        used.set(
          owner,
          dates.map(() => 0),
        );
      const committed = used.get(owner)!;
      let left = work.get(id)!,
        start = earliest,
        end = earliest,
        conflict = 0;
      for (let d = earliest + 1; left > 0 && d < dates.length; d++) {
        const free = capacity[d] - (sharing ? committed[d] : 0);
        if (free < Math.min(left, capacity[d])) conflict++;
        const minutes = Math.min(left, free);
        if (!minutes) continue;
        if (left === work.get(id)) start = d - 1;
        slots.push({
          day: dates[d],
          job: id,
          owner,
          minutes,
          capacity: capacity[d],
        });
        committed[d] += minutes;
        left -= minutes;
        end = d;
      }
      if (left > 0) return;
      // A delay is a lower bound, not extra effort on top of the requested person-days.
      end = Math.max(end, earliest + task.days!);
      if (!dates[end]) return;
      finish.set(id, end);
      rows.push({
        id,
        ready: earliest,
        start,
        finish: end,
        wait: start - earliest,
        conflict,
        effort: work.get(id)!,
      });
    }
    return { days: Math.max(...finish.values()), slots, rows };
  }
  const free = run(false, false),
    input = run(false, true),
    priority = run(true, true);
  if (!free || (!input && !priority))
    return {
      error:
        "730 天内无法排完或日期越界。检查零容量、临时占用与依赖，或拆分变更。",
    };
  const best =
    !input || (priority && priority.days < input.days) ? priority! : input;
  return {
    days: best.days,
    floor: baseline.days,
    deadline: dates[best.days],
    freeDays: free.days,
    priorityDays: priority?.days ?? Infinity,
    inputDays: input?.days ?? Infinity,
    method: best === input ? "原单顺序" : "关键项优先",
    placements: best.rows,
    slots: best.slots,
    owners: Array.from(people, (owner) => ({
      owner,
      minutes: best.slots
        .filter((s) => s.owner === owner)
        .reduce((v, s) => v + s.minutes, 0),
      available: available
        .get(owner)!
        .slice(1, best.days + 1)
        .reduce((a, b) => a + b, 0),
      bottleneck: best.rows.filter(
        (r) => byId.get(r.id)?.owner === owner && r.conflict > 0,
      ).length,
    })),
  };
}

export function levelBrief(r: Result, limit: string) {
  const days =
    /^\d+$/.test(limit) && Number.isSafeInteger(+limit) ? Number(limit) : null;
  return [
    "内部增量排期 · 日历试算",
    "依赖下限 " + r.floor + " 天",
    "只计各项日历和人日 " + r.freeDays + " 天",
    "共用人员 " + r.days + " 天 · " + r.method,
    "试算交付日 " + r.deadline,
    days === null
      ? "未核实顺延上限"
      : r.days > days
        ? "超过上限 " + (r.days - days) + " 天"
        : "尚余 " + (days - r.days) + " 天",
    "总投入 " + r.slots.reduce((n, s) => n + s.minutes, 0) + " 人分钟",
    "存在人员冲突的变更 " +
      r.placements.filter((p) => p.conflict > 0).length +
      " 项",
    "按每人日 8 小时，可拆分至多日。未写入合同或资源日历。",
  ].join("\n");
}
