"use client";

import {
  createContext,
  Dispatch,
  ReactNode,
  SetStateAction,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { validQueueParam } from "./queue-preferences";

const tabs = [
  "collaboration",
  "today",
  "intelligence",
  "evidence",
  "business",
  "service",
  "drafts",
  "memory",
  "profile",
  "members",
  "runs",
  "migration",
  "quality",
  "outcomes",
  "portfolio",
  "pilot",
];
const sections = ["overview", "presales", "delivery", "history"];
const tools = [
  "slides",
  "followupCheck",
  "tenderCheck",
  "deliveryCheck",
  "evidenceCheck",
  "coachCheck",
  "partnerCheck",
  "plan",
  "meetings",
  "firstVisit",
  "decision",
  "library",
  "memory",
  "review",
  "competitors",
  "bid",
  "delivery",
  "service",
  "fulfillment",
  "coaching",
  "responseBook",
  "successPlan",
  "pursuit",
  "acceptance",
];
const ids = [
  "opportunityId",
  "assignmentId",
  "caseId",
  "bidId",
  "rowId",
  "signalId",
  "radarWorkId",
  "verificationId",
] as const;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export type WorkspaceRoute = {
  tab: string;
  section?: string;
  tool?: string;
} & Partial<Record<(typeof ids)[number], string>>;
type Patch = Partial<WorkspaceRoute>;
type Entry = {
  route: WorkspaceRoute;
  values: Map<string, unknown>;
  focus?: string;
  scroll: number;
};
const home: WorkspaceRoute = { tab: "today" };
const message = "有尚未保存的修改。离开将放弃修改，取消可继续编辑。";
function url() {
  return new URL(window.location.href);
}
export function preferredSpace(allowed: string[]) {
  const requested =
    typeof window !== "undefined" && url().searchParams.get("space");
  return (
    (requested && allowed.includes(requested) && requested) || allowed[0] || ""
  );
}
export function isNewLayoutEnabled(
  space: string,
  classic: boolean,
  pilotSpaces: string | undefined,
) {
  const allowed = pilotSpaces
    ?.split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  return !classic && (!allowed?.length || allowed.includes(space));
}
function sanitize(input: Patch): WorkspaceRoute {
  const out: WorkspaceRoute = {
    tab: tabs.includes(input.tab ?? "") ? input.tab! : "today",
  };
  if (out.tab === "intelligence" && input.signalId)
    out.signalId = input.signalId;
  if (out.tab==="intelligence" && input.radarWorkId)out.radarWorkId=input.radarWorkId;
  if (out.tab === "collaboration") {
    if (input.opportunityId) out.opportunityId=input.opportunityId;
    if (["work","intake","organization","people","terms","channels","source","learning","handoff","priorities","dealroom","bidroom","fulfilment","practice"].includes(input.tool ?? "")) out.tool=input.tool;
    return out;
  }
  if (out.tab !== "business" || !input.opportunityId) return out;
  for (const key of ids)
    if (key !== "signalId" && key!=="radarWorkId" && input[key]) out[key] = input[key];
  if (sections.includes(input.section ?? "")) out.section = input.section;
  if (tools.includes(input.tool ?? "")) out.tool = input.tool;
  if (out.tool !== "review") delete out.verificationId;
  return out;
}
function routeFromUrl(space: string) {
  const params = url().searchParams;
  if (params.has("space") && params.get("space") !== space) return home;
  const route: Patch = {
    tab:
      params.get("tab") ??
      (params.has("radar_view") ? "intelligence" : "today"),
    section: params.get("section") ?? undefined,
    tool: params.get("tool") ?? undefined,
  };
  for (const key of ids) {
    const value = params.get(key);
    if (value && uuid.test(value)) route[key] = value;
  }
  return sanitize(route);
}
function fresh(route: WorkspaceRoute): Entry {
  return { route, values: new Map(), scroll: 0 };
}
// List presentation is local to the authenticated workspace. Never retain a
// document, an open drawer, a remote cursor or a form through this channel.
const listFields: ReadonlyMap<string, string[]> = new Map([
  ["today", ["work-queue-filters", "work-queue-page", "queue-phrase", "queue-more-filters"]],
  ["business", ["records-query", "records-stage", "records-mine", "records-due", "customers-mine", "customers-view", "records-view", "records-sort", "customers-query", "customers-type"]],
  ["collaboration", ["team-search", "team-mine"]],
  ["intelligence", ["radar-kind", "radar-filter"]],
  ["service", ["service-filter"]],
  ["evidence", ["directory-filter"]],
]);
const defaultEntry = fresh(home);
class Navigation {
  entry = defaultEntry;
  space = "";
  modern = false;
  private epoch = "";
  private index = 0;
  private entries: Entry[] = [];
  // Indices only. History already owns the view state; never copy its
  // fields, project labels or queries into browser storage or the URL.
  private trail: number[] = [];
  private pendingRestore?: AbortController;
  recent() {
    if (!this.modern || !this.space) return [];
    const origin = this.entry;
    return this.trail.map((index) => {
      const target = this.entries[index];
      return {
        route: target.route,
        resume: () => {
          const marker = window.history.state?.commercialEntry;
          if (
            this.entry !== origin || this.entries[index] !== target ||
            this.repairPop || marker?.epoch !== this.epoch ||
            marker.index !== this.index || index === this.index
          ) return;
          // The popstate path owns the unsaved-work guard and focus recovery.
          window.history.go(index - this.index);
        },
      };
    });
  }
  private remember(from: number) {
    this.trail = [from, ...this.trail.filter((i) =>
      i !== from && i !== this.index && i < this.entries.length
    )].slice(0, 24);
  }
  private listMemory = new Map<string, unknown>();
  private listeners = new Set<() => void>();
  readonly dirty = new Set<symbol>();
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  };
  snapshot = () => this.entry;
  private publish(entry: Entry) {
    this.entry = entry;
    for (const fn of this.listeners) fn();
  }
  canLeave = () => !this.dirty.size || window.confirm(document.querySelector('[data-r21][lang="en"]') ? "Discard your unsaved changes?" : message);
  private write(mode: "push" | "replace", route: WorkspaceRoute) {
    const location = url(),
      params = location.searchParams;
    const sameSpace = this.space && (!params.has("space") || params.get("space") === this.space);
    for (const key of [...params.keys()])
      if (
        !(sameSpace && route.tab === "today" && params.getAll(key).length === 1 && validQueueParam(key, params.get(key))) &&
        !(key === "layout" && ["classic", "stable"].includes(params.get(key) ?? "")) &&
        !(
          key === "radar_view" &&
          route.tab === "intelligence" &&
          ["all", "mine", "due", "stopped"].includes(params.get(key) ?? "")
        )
      )
        params.delete(key);
    if (uuid.test(this.space)) params.set("space", this.space);
    params.set("tab", route.tab);
    for (const key of ["section", "tool", ...ids] as const) {
      const value = route[key];
      if (value && (key === "section" || key === "tool" || uuid.test(value)))
        params.set(key, value);
    }
    const state = {
      ...window.history.state,
      commercialEntry: { epoch: this.epoch, index: this.index },
    };
    window.history[mode === "push" ? "pushState" : "replaceState"](
      state,
      "",
      location,
    );
  }
  reset(space: string, modern: boolean, restore = false, route = home) {
    if (this.modern && (!space || !modern)) {
      this.space = "";
      this.write("replace", home);
    }
    this.space = space;
    this.modern = modern;
    this.pendingRestore?.abort();
    this.trail = [];
    this.dirty.clear();
    this.listMemory.clear();
    this.epoch = crypto.randomUUID();
    this.index = 0;
    this.repairPop = false;
    const next = fresh(modern && restore ? routeFromUrl(space) : route);
    this.entries = [next];
    if (modern && space) this.write("replace", next.route);
    this.publish(next);
  }
  private capture() {
    this.entry.scroll = window.scrollY;
    for (const name of listFields.get(this.entry.route.tab) ?? []) {
      if (this.entry.values.has(name)) this.listMemory.set(name, this.entry.values.get(name));
      else this.listMemory.delete(name);
    }
    const key = document.activeElement?.closest<HTMLElement>(
      "[data-return-focus]",
    )?.dataset.returnFocus;
    this.entry.focus = key;
  }
  private restore(entry: Entry) {
    if (typeof requestAnimationFrame === "undefined") return;
    this.pendingRestore?.abort();
    const pending = new AbortController();
    this.pendingRestore = pending;
    // Stop deferred restoration the moment the user takes control.
    const cancel = () => pending.abort();
    for (const action of ["keydown", "pointerdown", "wheel", "touchstart"]) {
      window.addEventListener(action, cancel, {
        capture: true, passive: true, signal: pending.signal,
      });
    }
    // History can be restored before the queue has mounted, or while a
    // cached list is being replaced. Do not make keyboard focus wait for
    // a scroll height that may never be reached after a viewport change.
    const deadline = performance.now() + 1800;
    let focused: HTMLElement | null = null;
    let stable = 0;
    const apply = () => {
      if (pending.signal.aborted || this.entry !== entry) return;
      const target = entry.focus
        ? [...document.querySelectorAll<HTMLElement>("[data-return-focus]")].find(
            (node) =>
              node.dataset.returnFocus === entry.focus &&
              !node.closest("[hidden], [inert]") &&
              !node.matches(":disabled"),
          )
        : undefined;
      const active = document.activeElement;
      if (focused && active !== focused && active !== document.body) {
        // A dialog or assistive technology has taken control.
        cancel();
        return;
      }
      if (target && target !== focused) {
        target.focus({ preventScroll: true });
        if (document.activeElement === target) focused = target;
        stable = 0;
      }
      const waitingForLayout = entry.scroll > 0 &&
        document.documentElement.scrollHeight < entry.scroll + window.innerHeight;
      const settled = !entry.focus || (target && focused === target && ++stable >= 3);
      if ((!settled || waitingForLayout) && performance.now() < deadline) {
        requestAnimationFrame(apply);
        return;
      }
      cancel();
      if (!target || focused !== target) {
        (document.getElementById("commercial-content") ||
          document.getElementById("collaboration-main"))?.focus({ preventScroll: true });
      }
      if (window.scrollY !== entry.scroll) window.scrollTo(0, entry.scroll);
    };
    requestAnimationFrame(apply);
  }
  stopRestoring = () => this.pendingRestore?.abort();
  go = (patch: Patch, mode: "push" | "replace" = "push") => {
    if (!this.modern || !this.space) return;
    const prev = this.entry.route;
    const changedTab = patch.tab !== undefined && patch.tab !== prev.tab;
    const changedProject =
      "opportunityId" in patch && patch.opportunityId !== prev.opportunityId;
    const next = sanitize({
      ...(changedTab || changedProject ? { tab: prev.tab } : prev),
      ...patch,
    });
    if (JSON.stringify(prev) === JSON.stringify(next) || !this.canLeave())
      return;
    this.capture();
    this.dirty.clear();
    if (mode === "push") {
      this.entries.splice(++this.index);
      this.remember(this.index - 1);
    }
    const entry = fresh(next);
    // The radar shows its list beside the selected notice. Keep those controls
    // for the new selection as well as the original Back entry.
    if (prev.tab === "intelligence" && next.tab === prev.tab && next.signalId) {
      for (const name of ["radar-section", "radar-kind", "radar-filter"]) {
        if (this.entry.values.has(name))
          entry.values.set(name, this.entry.values.get(name));
      }
    }
    // Back/Forward still use their exact Entry. A fresh navigation inherits
    // just the latest filters. Never narrow a direct link to a different notice.
    if (!(next.tab === "intelligence" && (next.signalId || next.radarWorkId))) {
      for (const name of listFields.get(next.tab) ?? []) {
        if (this.listMemory.has(name)) entry.values.set(name, this.listMemory.get(name));
      }
    }
    this.entries[this.index] = entry;
    this.write(mode, next);
    this.publish(entry);
    this.restore(entry);
    return true;
  };
  back = () => {
    if (this.modern && this.index > 0) window.history.back();
  };
  backToQueue = () => {
    const current = this.entry.route.opportunityId;
    for (let i = this.index - 1; i >= 0; i--) {
      if (!current || this.entries[i].route.opportunityId !== current) {
        window.history.go(i - this.index);
        return;
      }
    }
    this.go({ tab: "business", opportunityId: undefined }, "replace");
  };
  get canBack() {
    return this.index > 0;
  }
  private repairPop = false;
  onPop = (event: PopStateEvent) => {
    if (!this.modern || !this.space) return;
    if (this.repairPop) {
      this.repairPop = false;
      return;
    }
    const marker = event.state?.commercialEntry;
    if (marker?.epoch !== this.epoch || !this.entries[marker.index]) {
      this.write("replace", this.entry.route);
      return;
    }
    if (marker.index === this.index) return;
    if (!this.canLeave()) {
      this.repairPop = true;
      window.history.go(this.index - marker.index);
      return;
    }
    this.capture();
    this.dirty.clear();
    const from = this.index;
    this.index = marker.index;
    this.remember(from);
    const entry = this.entries[this.index];
    this.publish(entry);
    this.restore(entry);
  };
}
const Context = createContext<Navigation | null>(null);
export function WorkspaceNavigationProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [store] = useState(() => new Navigation());
  useEffect(() => {
    const unload = (event: BeforeUnloadEvent) => {
      if (store.dirty.size) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("popstate", store.onPop);
    window.addEventListener("beforeunload", unload);
    return () => {
      store.stopRestoring();
      window.removeEventListener("popstate", store.onPop);
      window.removeEventListener("beforeunload", unload);
    };
  }, [store]);
  return <Context.Provider value={store}>{children}</Context.Provider>;
}
const noop = () => {};
const emptySubscribe = () => noop;
const emptySnapshot = () => defaultEntry;
export function useWorkspaceNavigation() {
  const store = useContext(Context);
  const entry = useSyncExternalStore(
    store?.subscribe ?? emptySubscribe,
    store?.snapshot ?? emptySnapshot,
    emptySnapshot,
  );
  return {
    backToQueue: store?.backToQueue ?? noop,
    canLeave: store?.canLeave ?? (() => true),
    modern: store?.modern ?? false,
    route: entry.route,
    go: store?.go ?? noop,
    back: store?.back ?? noop,
    canBack: store?.canBack ?? false,
  };
}
export function useNavigationTrail() {
  const store = useContext(Context);
  const entry = useSyncExternalStore(
    store?.subscribe ?? emptySubscribe,
    store?.snapshot ?? emptySnapshot,
    emptySnapshot,
  );
  return {
    route: store?.modern ? entry.route : undefined,
    recent: store?.recent() ?? [],
  };
}
export function useNavigationSession() {
  const store = useContext(Context);
  if (!store) throw new Error("WorkspaceNavigationProvider required");
  return store;
}
export function useReturnState<T>(
  name: string,
  initial: T | (() => T),
): [T, Dispatch<SetStateAction<T>>] {
  const store = useContext(Context);
  const entry = useSyncExternalStore(
    store?.subscribe ?? emptySubscribe,
    store?.snapshot ?? emptySnapshot,
    emptySnapshot,
  );
  const [local, setLocal] = useState<T>(initial);
  const [, render] = useState(0);
  const value =
    store?.modern && entry.values.has(name)
      ? (entry.values.get(name) as T)
      : local;
  const set = useCallback<Dispatch<SetStateAction<T>>>(
    (update) => {
      if (!store?.modern) {
        setLocal(update);
        return;
      }
      if (store.entry !== entry) return;
      const previous = entry.values.has(name)
        ? (entry.values.get(name) as T)
        : local;
      entry.values.set(
        name,
        typeof update === "function"
          ? (update as (v: T) => T)(previous)
          : update,
      );
      render((v) => v + 1);
    },
    [entry, local, name, store],
  );
  return [value, store?.modern ? set : setLocal];
}
export function useWorkspaceUnsaved(dirty: boolean) {
  const store = useContext(Context),
    key = useRef(Symbol());
  useEffect(() => {
    if (!store || !dirty) return;
    const token = key.current;
    store.dirty.add(token);
    return () => {
      store.dirty.delete(token);
    };
  }, [store, dirty]);
  // Successful saves may navigate before React runs this effect’s cleanup.
  // Only release the submitting form, never another unsaved editor.
  return useCallback(() => { store?.dirty.delete(key.current); }, [store]);
}
