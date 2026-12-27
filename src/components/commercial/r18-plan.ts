/** Internal finish-to-start what-if analysis. Units are extra calendar days. */
export type Task = { id: string; days?: number; before: string[] };
type Window = { id: string; start: number; finish: number; slack: number };
export type Plan =
  { days: number; windows: Window[] } | { error: string; affected: string[] };

export function schedule(rows: Task[]): Plan {
  const tasks = new Map(rows.map((t) => [t.id, t]));
  if (!rows.length || tasks.size !== rows.length)
    return { error: "变更为空或重复", affected: [] };
  const successors = new Map(rows.map((t) => [t.id, [] as string[]]));
  const pending = new Map<string, number>();
  const ready: string[] = [];
  for (const { id, before, days } of rows) {
    if (!Number.isSafeInteger(days) || days! < 0)
      return { error: "顺延天数缺失或不合规", affected: [id] };
    if (
      new Set(before).size !== before.length ||
      before.some((b) => !tasks.has(b) || b === id)
    )
      return { error: "前置项重复、缺失或指向自己", affected: [id] };
    for (const b of before) successors.get(b)!.push(id);
    pending.set(id, before.length);
    if (!before.length) ready.push(id);
  }
  const finish = new Map<string, number>(),
    windows: Window[] = [];
  let days = 0;
  for (let i = 0; i < ready.length; i++) {
    const id = ready[i],
      task = tasks.get(id)!;
    const start = task.before.reduce((s, b) => Math.max(s, finish.get(b)!), 0);
    const end = start + task.days!;
    if (!Number.isSafeInteger(end))
      return { error: "顺延合计超出可计算范围", affected: [id] };
    finish.set(id, end);
    days = Math.max(days, end);
    windows.push({ id, start, finish: end, slack: 0 });
    for (const next of successors.get(id)!) {
      const left = pending.get(next)! - 1;
      pending.set(next, left);
      if (!left) ready.push(next);
    }
  }
  if (finish.size !== rows.length)
    return {
      error: "存在循环依赖，请检查以下项目及其前置项",
      affected: rows.filter((t) => !finish.has(t.id)).map((t) => t.id),
    };
  const latest = new Map<string, number>();
  for (let i = windows.length - 1; i >= 0; i--) {
    const w = windows[i],
      end = successors
        .get(w.id)!
        .reduce((best, s) => Math.min(best, latest.get(s)!), days);
    w.slack = end - w.finish;
    latest.set(w.id, w.start + w.slack);
  }
  return { days, windows };
}

export function margin(limit: string, used: number | null, precision = 2) {
  if (!limit.trim()) return "未设上限";
  if (!/^\d+(?:\.\d{1,2})?$/.test(limit) || (!precision && limit.includes(".")))
    return "上限无效";
  if (used == null || !Number.isFinite(used)) return "待补估算";
  const scale = 10 ** precision;
  const a = Math.round(Number(limit) * scale),
    b = Math.round(used * scale);
  if (!Number.isSafeInteger(a) || !Number.isSafeInteger(b)) return "超出范围";
  return a === b
    ? "刚好用尽"
    : (a < b ? "超出 " : "余 ") + Math.abs(a - b) / scale;
}

export function calendarEnd(date: string, days: number) {
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
    !Number.isSafeInteger(days) ||
    days < 0
  )
    return null;
  const at = Date.parse(date + "T00:00:00Z");
  if (!Number.isFinite(at) || new Date(at).toISOString().slice(0, 10) !== date)
    return null;
  const end = new Date(at + days * 86400000);
  return Number.isFinite(end.getTime()) && end.getUTCFullYear() <= 9999
    ? end.toISOString().slice(0, 10)
    : null;
}
