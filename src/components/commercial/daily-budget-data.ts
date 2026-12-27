import type { Timeline } from "./daily-schedule-data";

export type BudgetDraft = {
  capacity: string;
  durations: Map<string, string>;
  later: Map<string, string>;
  first: string | null;
};
export function freshDraft(day: Timeline): BudgetDraft {
  return {
    capacity: String(Math.min(day.available, 120)),
    durations: new Map(),
    later: new Map(),
    first: null,
  };
}
export function minutes(value: string, min: number, max: number) {
  if (!/^\d{1,4}$/.test(value)) return null;
  const n = Number(value);
  return n >= min && n <= max ? n : null;
}
export function allocate(day: Timeline, draft: BudgetDraft) {
  const cap = minutes(draft.capacity, 0, day.available);
  const ordered = day.rows.slice();
  if (draft.first)
    ordered.sort(
      (a, b) => Number(b.id === draft.first) - Number(a.id === draft.first),
    );
  let used = 0,
    requested = 0,
    overflow = 0;
  const tasks = ordered.map((row) => {
    const duration = draft.durations.get(row.id) ?? "30";
    const cost = minutes(duration, 1, 1440);
    const later = draft.later.get(row.id);
    const exceeds = !!later && !!row.day && later > row.day;
    let status: "later" | "allocated" | "overflow" | "invalid" = "invalid";
    if (later) status = "later";
    else if (cost !== null && cap !== null) {
      requested += cost;
      if (used + cost <= cap) {
        used += cost;
        status = "allocated";
      } else {
        overflow++;
        status = "overflow";
      }
    }
    const atRisk =
      status === "allocated" &&
      row.due !== null &&
      day.epoch + used * 60000 > row.due;
    return { row, duration, cost, later, exceeds, status, atRisk };
  });
  const valid = cap !== null && tasks.every((task) => task.cost !== null);
  return { cap, used, requested, overflow, valid, tasks };
}
