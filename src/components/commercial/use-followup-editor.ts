"use client";

import {
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { CommercialApiError } from "@/lib/api/commercial";
import { businessApi, type Opportunity } from "@/lib/api/commercial-business";
import type { TeamPanelProps } from "./r21-shared";
import { canEditFollowup, useFollowupBuffer } from "./use-followup-session";

type Status =
  | "ready"
  | "checking"
  | "hidden"
  | "review"
  | "saving"
  | "saved"
  | "matched"
  | "offline"
  | "invalid"
  | "denied";
const statusCode = (err: unknown) =>
  err instanceof CommercialApiError ? err.status : 0;

export function useFollowupEditor(
  props: TeamPanelProps & { saved: (row: Opportunity) => void },
) {
  const {
    opportunity,
    userId: user,
    space: { space_id: space, role },
    token,
  } = props;
  const project = opportunity.id;
  const key = JSON.stringify([user, space, project]);
  const { store, draft } = useFollowupBuffer(key);
  const [verified, remember] = useState<Opportunity>();
  const current =
    verified && verified.revision > opportunity.revision
      ? verified
      : opportunity;
  const [status, show] = useState<Status>(() => (draft ? "checking" : "ready"));
  const newest = useRef(current.revision);
  useLayoutEffect(() => {
    newest.current = Math.max(current.revision, newest.current);
  }, [current.revision]);
  const field = useRef<HTMLTextAreaElement>(null);
  const version = useRef(0);
  const review = useRef<HTMLDivElement>(null);
  const active = (n: number) => n === version.current && !document.hidden;
  const allowed = (r: Opportunity) =>
    r.id === project && r.space_id === space && canEditFollowup(r, user, role);
  const writable = allowed(opportunity) && allowed(current);
  const needsReview =
    !!draft && (status === "review" || draft.revision !== current.revision);
  const text = draft?.text ?? current.next_action;
  const canSave =
    writable &&
    !!draft &&
    !!text.trim() &&
    text.trim() !== current.next_action &&
    !needsReview &&
    (status === "ready" || status === "invalid");

  function revoke(err?: unknown) {
    store.set(key);
    show("denied");
    if (statusCode(err) === 401) props.onExpired();
    else
      props.onForbidden(
        err instanceof CommercialApiError && err.code === "source_access_denied"
          ? "source"
          : undefined,
      );
  }
  function apply(row: Opportunity) {
    remember(row);
    if (row.revision > newest.current) props.saved(row);
  }
  function settle(row: Opportunity, kind: "matched" | "saved") {
    store.set(key);
    apply(row);
    show(kind);
  }

  // A second tab, a stale roster and an interrupted PATCH all need a fresh
  // authorisation and a fresh version. Never repeat the PATCH implicitly.
  async function check(reason: "return" | "manual" | "conflict" | "uncertain") {
    const n = ++version.current;
    store.expire();
    const cached = store.read(key);
    if (!cached) {
      show("ready");
      return;
    }
    if (reason === "conflict") store.set(key, { ...cached, conflicted: true });
    show("checking");
    try {
      const me = await store.api.me(token);
      if (!active(n)) return;
      if (
        me.user_id !== user ||
        me.spaces.find((s) => s.space_id === space)?.role !== role ||
        cached.role !== role
      ) {
        revoke();
        return;
      }
      const row = await businessApi.opportunity(token, project);
      if (!active(n)) return;
      if (!allowed(row)) {
        revoke();
        return;
      }
      if (!store.read(key)) {
        show("ready");
        return;
      }
      if (row.revision < newest.current || row.revision < cached.revision) {
        show("offline");
        return;
      }
      if (row.next_action === cached.text.trim()) {
        settle(row, "matched");
        return;
      }
      if (
        (reason === "conflict" || cached.conflicted) &&
        row.revision === cached.revision
      ) {
        show("offline");
        return;
      }
      apply(row);
      show("review");
      if (reason !== "return")
        requestAnimationFrame(() => {
          if (active(n)) review.current?.focus();
        });
    } catch (err) {
      if (!active(n)) return;
      if ([401, 403, 404, 410].includes(statusCode(err))) revoke(err);
      else show("offline");
    }
  }
  const recheck = useEffectEvent(() => void check("return"));
  useEffect(() => {
    if (!writable || (draft && draft.role !== role)) {
      version.current++;
      store.set(key);
    }
  }, [draft, writable, role, key, store]);
  useEffect(() => {
    let mounted = true;
    const cancel = () => {
      version.current++;
    };
    function conceal() {
      cancel();
      store.park(key);
      show("hidden");
    }
    function visibility() {
      if (document.hidden) conceal();
      else recheck();
    }
    if (store.read(key) || document.hidden)
      void Promise.resolve().then(() => {
        if (mounted) visibility();
      });
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", conceal);
    window.addEventListener("pageshow", visibility);
    return () => {
      mounted = false;
      cancel();
      store.park(key);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", conceal);
      window.removeEventListener("pageshow", visibility);
    };
  }, [key, store, token]);

  function edit(value: string) {
    store.set(
      key,
      value === current.next_action
        ? undefined
        : {
            user,
            space,
            role,
            project,
            revision: current.revision,
            text: value,
          },
    );
    show("ready");
  }
  function choose(keep: boolean) {
    store.expire();
    const pending = store.read(key);
    edit(keep && pending ? pending.text : current.next_action);
    requestAnimationFrame(() => field.current?.focus());
  }
  async function save() {
    if (
      !draft ||
      !canSave ||
      document.hidden ||
      draft !== store.read(key) ||
      draft.revision < newest.current
    )
      return;
    const n = ++version.current;
    show("saving");
    try {
      const result = await businessApi.updateOpportunity(token, project, {
        expected_revision: draft.revision,
        next_action: text.trim(),
      });
      if (!active(n)) return;
      if (!allowed(result)) {
        revoke();
        return;
      }
      if (
        result.revision < newest.current ||
        result.revision <= draft.revision ||
        result.next_action !== text.trim()
      ) {
        await check("uncertain");
        return;
      }
      settle(result, "saved");
    } catch (err) {
      if (!active(n)) return;
      const code = statusCode(err);
      if ([401, 403, 404, 410].includes(code)) revoke(err);
      else if (code === 422) show("invalid");
      else await check(code === 409 || code === 412 ? "conflict" : "uncertain");
    }
  }
  return {
    row: current,
    field,
    review,
    text,
    draft,
    writable,
    canSave,
    status,
    hidden:
      status === "hidden" ||
      status === "checking" ||
      status === "denied" ||
      status === "offline" ||
      (!!draft && draft.role !== role),
    needsReview,
    edit,
    save,
    choose,
    check: () => void check("manual"),
  };
}
