"use client";

import {
  createContext,
  useContext,
  useEffect,
  useImperativeHandle,
  useState,
  useSyncExternalStore,
  type ReactNode,
  type RefObject,
} from "react";
import {
  commercialApi,
  type CommercialApi,
  type SpaceRole,
} from "@/lib/api/commercial";
import type { Opportunity } from "@/lib/api/commercial-business";

export function canEditFollowup(
  row: Opportunity,
  user: string,
  role: SpaceRole,
) {
  return (
    row.stage !== "won" &&
    row.stage !== "lost" &&
    (role === "owner" ||
      role === "editor" ||
      (role === "reviewer" && row.owner_id === user))
  );
}

type Pending = {
  user: string;
  space: string;
  role: SpaceRole;
  project: string;
  revision: number;
  conflicted?: boolean;
  text: string;
};
type Parked = { timer: ReturnType<typeof setTimeout>; expires: number };
const retention = 30 * 60 * 1000;

// Lives only in the keyed workspace provider. Nothing is written to navigation
// history, Web Storage, other tabs, logs, the API or the clipboard.
class FollowupBuffer {
  constructor(readonly api: Pick<CommercialApi, "me">) {}
  private drafts = new Map<string, Pending>();
  private parked = new Map<string, Parked>();
  private listeners = new Set<() => void>();
  subscribe = (callback: () => void) => {
    this.listeners.add(callback);
    return () => {
      this.listeners.delete(callback);
    };
  };
  read(id: string) {
    return this.drafts.get(id);
  }
  private notify() {
    this.listeners.forEach((callback) => callback());
  }
  private cancel(id: string) {
    const job = this.parked.get(id);
    if (job) clearTimeout(job.timer);
    this.parked.delete(id);
  }
  set(id: string, value?: Pending) {
    this.cancel(id);
    if (value) this.drafts.set(id, value);
    else if (!this.drafts.delete(id)) return;
    this.notify();
  }
  park(id: string) {
    if (!this.drafts.has(id) || this.parked.has(id)) return;
    this.parked.set(id, {
      timer: setTimeout(() => this.set(id), retention),
      expires: Date.now() + retention,
    });
  }
  // Timers may have been suspended while the tab was inactive.
  expire = () => {
    for (const [id, job] of this.parked)
      if (job.expires <= Date.now()) this.set(id);
  };
  reconcile = (rows: Opportunity[]) => {
    const visible = new Map(rows.map((r) => [r.id, r]));
    for (const [id, d] of this.drafts) {
      const item = visible.get(d.project);
      if (
        !item ||
        item.space_id !== d.space ||
        !canEditFollowup(item, d.user, d.role)
      )
        this.set(id);
    }
  };
  clear = () => {
    for (const id of this.drafts.keys()) this.set(id);
  };
  hasPending = () => {
    this.expire();
    return this.drafts.size > 0;
  };
  warn = (event: BeforeUnloadEvent) => {
    if (!this.hasPending()) return;
    event.preventDefault();
    event.returnValue = true;
  };
}
const Context = createContext<FollowupBuffer | null>(null);
export function FollowupSession({
  api,
  hasDrafts,
  children,
}: {
  api: Pick<CommercialApi, "me">;
  children: ReactNode;
  hasDrafts?: RefObject<(() => boolean) | null>;
}) {
  const [store] = useState(() => new FollowupBuffer(api));
  useImperativeHandle(hasDrafts, () => store.hasPending, [store]);
  useEffect(() => {
    window.addEventListener("beforeunload", store.warn);
    window.addEventListener("pagehide", store.clear);
    return () => {
      window.removeEventListener("beforeunload", store.warn);
      window.removeEventListener("pagehide", store.clear);
      store.clear();
    };
  }, [store]);
  return <Context.Provider value={store}>{children}</Context.Provider>;
}

const noop = () => {};
export function useFollowupRoster() {
  return useContext(Context)?.reconcile ?? noop;
}
export function useFollowupBuffer(id: string) {
  const session = useContext(Context);
  const [fallback] = useState(() => new FollowupBuffer(commercialApi));
  const store = session ?? fallback;
  const draft = useSyncExternalStore(
    store.subscribe,
    () => store.read(id),
    () => undefined,
  );
  return { store, draft };
}
