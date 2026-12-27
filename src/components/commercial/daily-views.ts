export type DailyOrder = "priority" | "deadline" | "mine" | "due";
export type DailyView = { order: DailyOrder; category: number; alert: string };
export const maxViews = 6;
export const sameView = (a: DailyView, b: DailyView) =>
  a.order === b.order && a.category === b.category && a.alert === b.alert;
export function viewKey(user: string, space: string, role: string) {
  return "af.daily.v1." + JSON.stringify([user, space, role]);
}
export function decodeViews(raw: string | null, alerts: string[]): DailyView[] {
  if (!raw || raw.length > 2048) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed) || parsed.length > maxViews) return [];
    const valid: DailyView[] = [];
    for (const row of parsed) {
      if (
        !row ||
        typeof row !== "object" ||
        Object.keys(row).length !== 3 ||
        !["priority", "deadline", "mine", "due"].includes(row.order) ||
        !Number.isInteger(row.category) ||
        row.category < 0 ||
        row.category > 4 ||
        !(row.alert === "" || alerts.includes(row.alert))
      )
        continue;
      const cleaned = {
        order: row.order,
        category: row.category,
        alert: row.alert,
      };
      if (!valid.some((v) => sameView(v, cleaned))) valid.push(cleaned);
    }
    return valid;
  } catch {
    return [];
  }
}

export type ScopeDelta = {
  added: number;
  removed: number;
  moved: number;
  partial: boolean;
};
export function scopeDelta(
  current: string[],
  target: string[],
  partial: boolean,
): ScopeDelta {
  const before = new Set(current),
    after = new Set(target);
  const common = [...before].filter((id) => after.has(id));
  const reordered = [...after].filter((id) => before.has(id));
  return {
    added: after.size - common.length,
    removed: before.size - common.length,
    moved: common.filter((id, n) => id !== reordered[n]).length,
    partial,
  };
}
