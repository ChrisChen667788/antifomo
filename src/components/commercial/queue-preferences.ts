const views = ["all", "actionable", "evidence_needed", "closed"] as const;
const dates = ["all", "today", "week", "past", "unknown"] as const;
const sorts = ["due", "priority"] as const;
type View = (typeof views)[number];
type DateScope = (typeof dates)[number];
type Sort = (typeof sorts)[number];
export type QueueFilters = { view: View; due: DateScope; sort: Sort; owner: string };
export const defaultQueueFilters: QueueFilters = { view: "all", due: "all", sort: "due", owner: "all" };
const uuid = /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i;

function checked(input: Record<string, unknown>): Partial<QueueFilters> {
  const value: Partial<QueueFilters> = {};
  if (views.includes(input.view as View)) value.view = input.view as View;
  if (dates.includes(input.due as DateScope)) value.due = input.due as DateScope;
  if (sorts.includes(input.sort as Sort)) value.sort = input.sort as Sort;
  if (typeof input.owner === "string" && (["all", "mine"].includes(input.owner) || uuid.test(input.owner))) value.owner = input.owner;
  return value;
}
export function validQueueParam(key: string, item: string | null) {
  const field = key.slice(6);
  return key.startsWith("queue_") && Object.hasOwn(checked({ [field]: item }), field);
}
function preferenceKey(space: string, user?: string) {
  return space && user ? "antifomo:queue:v1:" + encodeURIComponent(space) + ":" + encodeURIComponent(user) : "";
}
export function loadQueueFilters(space: string, user?: string): QueueFilters {
  const result = { ...defaultQueueFilters };
  if (typeof window === "undefined") return result;
  const key = preferenceKey(space, user);
  try {
    const saved = key && JSON.parse(localStorage.getItem(key) ?? "null");
    if (saved && typeof saved === "object") Object.assign(result, checked(saved));
  } catch { /* Storage may be unavailable or the old preference malformed. */ }
  const query = new URLSearchParams(window.location.search);
  if ((!query.has("space") || query.get("space") === space) && (!query.has("tab") || query.get("tab") === "today")) {
    Object.assign(result, checked(Object.fromEntries(Object.keys(result).map(k => [k, query.get("queue_" + k)]))));
  }
  return result;
}
export function saveQueueFilters(space: string, user: string | undefined, value: QueueFilters) {
  const fields = checked(value);
  const key = preferenceKey(space, user);
  if (key) {
    try { localStorage.setItem(key, JSON.stringify(fields)); } catch { /* Session navigation still works. */ }
  }
  // An explicitly shared filtered link should also reflect subsequent edits.
  const address = new URL(window.location.href);
  if (address.searchParams.get("space") !== space || address.searchParams.get("tab") !== "today") return;
  if (![...address.searchParams.keys()].some(k => k.startsWith("queue_"))) return;
  for (const [k, v] of Object.entries(fields)) address.searchParams.set("queue_" + k, v);
  window.history.replaceState(window.history.state, "", address);
}
