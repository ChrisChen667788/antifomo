"use client";
import { JointDiscovery } from "./r19-pursuit";
import { DemandSubmission } from "./demand-events";
import { ProductVerification } from "./product-verification";
import { useCallback, useEffect, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { libraryApi, type LibraryEntry } from "@/lib/api/commercial-library";
import {
  projectPath,
  sendJSON,
  type ProjectRecord,
} from "@/lib/api/commercial-project";
import { ProjectForm } from "./project-form";
import type { ProjectProps } from "./project-tools";
import {
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

import { useWorkspaceNavigation } from "./workspace-navigation";

type Basis = {
  subject: string;
  title: string;
  body: string;
  scope: string;
  limitations: string;
  product_version: string;
  expires_at: string;
  sources: { quote?: string; migration_item_id?: string }[];
};
type Card = ProjectRecord<{
  state: "pending" | "supported" | "needs_review";
  bid_focus?: { role: "sales" | "sa" | "delivery" };
  objection?: string;
  unresolved?: string;
  entry_id?: string;
  entry_revision?: number;
  basis: Basis | null;
}>;

export function R7Sales(props: ProjectProps) {
  return (
    <Objections
      key={props.space.space_id + props.opportunity.id + props.token}
      {...props}
    />
  );
}
function Objections(props: ProjectProps) {
  const { token, space, opportunity } = props;
  const { modern } = useWorkspaceNavigation();
  const [formOpen, setFormOpen] = useState(false),
    [loaded, setLoaded] = useState(false);
  const path = projectPath(opportunity.id) + "/sales-development/objections";
  const [cards, setCards] = useState<Card[]>([]);
  const [claims, setClaims] = useState<LibraryEntry[]>([]);
  const [search, setSearch] = useState(""),
    [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0),
    [total, setTotal] = useState(0);
  const [editing, setEditing] = useState("");
  const [refresh, setRefresh] = useState(0);
  const { perform, error, busy, setMessage, setError, message } =
    useCommercialAction(props);
  const idem = useIdempotency();
  const reload = useCallback(() => {
    setCards([]);
    setLoaded(false);
    setClaims([]);
    setRefresh((n) => n + 1);
  }, []);
  useEffect(() => {
    let live = true;
    void perform(() => commercialRequest<{ items: Card[] }>(path, token)).then(
      (result) => {
        if (live) {
          setCards(result?.value.items ?? []);
          setLoaded(!!result);
        }
      },
    );
    return () => {
      live = false;
    };
  }, [perform, path, token, refresh]);
  useEffect(() => {
    window.addEventListener("focus", reload);
    const due = cards.flatMap((c) =>
      c.data.basis ? [new Date(c.data.basis.expires_at).getTime()] : [],
    );
    const wait = due.length ? Math.min(...due) - Date.now() : Infinity;
    const timer = Number.isFinite(wait)
      ? window.setTimeout(reload, Math.min(2147483647, Math.max(1000, wait)))
      : undefined;
    return () => {
      window.removeEventListener("focus", reload);
      window.clearTimeout(timer);
    };
  }, [cards, reload]);
  useEffect(() => {
    let live = true;
    void perform(() =>
      libraryApi.list(
        token,
        "capability-claims",
        space.space_id,
        opportunity.id,
        query,
        offset,
      ),
    ).then((result) => {
      if (live && result) {
        setClaims(
          result.value.items.filter(
            (row) =>
              row.usable &&
              row.data.subject_type === "competitor" &&
              !["unknown", "candidate"].includes(row.data.claim_type ?? ""),
          ),
        );
        setTotal(result.value.total);
      } else if (live) {
        setClaims([]);
        setTotal(0);
      }
    });
    return () => {
      live = false;
    };
  }, [token, space.space_id, opportunity.id, query, offset, perform, refresh]);
  const current = cards.find((c) => c.id === editing);
  const pins = claims.map((c) => ({
    key: c.id + ":" + c.revision,
    id: c.id,
    revision: c.revision,
    label:
      c.data.subject_name +
      " · " +
      c.data.title +
      " · 第 " +
      c.revision +
      " 版",
  }));
  const prior = current?.data;
  let original = "";
  if (prior?.basis && prior.entry_id && prior.entry_revision) {
    original = prior.entry_id + ":" + prior.entry_revision;
    if (!pins.some((pin) => pin.key === original)) {
      pins.push({
        key: original,
        id: prior.entry_id,
        revision: prior.entry_revision,
        label: prior.basis.title + " · 第 " + prior.entry_revision + " 版",
      });
    }
  }
  async function save(fields: Record<string, string>) {
    if (editing && !current) {
      setError("原问题当前不可读，请重新核对。");
      return false;
    }
    const entry = pins.find((pin) => pin.key === fields.entry_id);
    if (fields.entry_id && !entry) {
      setError("资料列表已变更，请重新选择依据。");
      return false;
    }
    const data = {
      objection: fields.objection,
      unresolved: fields.unresolved,
      entry_id: entry?.id ?? null,
      entry_revision: entry?.revision ?? null,
      ...(current ? { expected_revision: current.revision } : {}),
    };
    const url = path + (current ? "/" + current.id : "");
    const result = await perform(() =>
      commercialRequest<Card>(
        url,
        token,
        sendJSON({ ...data, idempotency_key: idem({ url, ...data }) }),
      ),
    );
    if (result) {
      setCards((old) => [
        result.value,
        ...old.filter((c) => c.id !== result.value.id),
      ]);
      setEditing("");
      setFormOpen(false);
      setMessage("已保存异议与待核问题。");
    }
    return !!result;
  }
  const list = cards.map((c) => (
    <article key={c.id} className="border-t py-3">
      <h3 className="font-semibold">
        {c.data.objection ?? "依据已变更或超出当前可读范围"}
      </h3>
      {c.data.basis ? (
        <>
          <p>
            {c.data.bid_focus
              ? { sales: "销售", sa: "售前", delivery: "交付" }[
                  c.data.bid_focus.role
                ] + "待核问题"
              : "有据可答"}{" "}
            · {c.data.basis.subject} · {c.data.basis.product_version}
          </p>
          <blockquote className="my-2 border-l-2 pl-2">
            {c.data.basis.body}
          </blockquote>
          <p>
            {modern && "适用范围 · "}
            {c.data.basis.scope}
            {c.data.basis.limitations && " · " + c.data.basis.limitations}
          </p>
          <details>
            <summary>
              依据 · {c.data.basis.title} · 第 {c.data.entry_revision} 版
            </summary>
            {c.data.basis.sources.map((r, i) => (
              <p key={i}>
                {r.quote ?? "已核验的迁移资料 " + r.migration_item_id}
              </p>
            ))}
            <p>
              有效至{" "}
              {new Date(c.data.basis.expires_at).toLocaleDateString("zh-CN")}
            </p>
          </details>
        </>
      ) : (
        <p>
          {c.data.state === "needs_review"
            ? "重新选取有效依据后再答复。"
            : "仍需查证竞品事实。"}
        </p>
      )}
      {c.data.objection && (
        <DemandSubmission
          props={props}
          kind="competitor_objection"
          id={c.id}
          revision={c.revision}
        />
      )}
      {c.data.unresolved && <p>待核 · {c.data.unresolved}</p>}
      {canReview(space.role) && c.data.objection && (
        <ProductVerification
          key={c.revision}
          {...props}
          origin="competitor_objection"
          sourceId={c.id}
          revision={c.revision}
          question={c.data.unresolved || c.data.objection}
        />
      )}
      {canReview(space.role) && (
        <button
          className={secondaryClass}
          onClick={() => {
            setEditing(c.id);
            setFormOpen(true);
          }}
        >
          修订异议
        </button>
      )}
    </article>
  ));
  return (
    <Panel title="客户竞品异议">
      <JointDiscovery project={props} feedbackOnly />
      <Notice error={error} message={message} />
      <button
        className={secondaryClass}
        disabled={busy}
        onClick={() => {
          reload();
          void props.onRecheckSources?.();
        }}
      >
        重新核对依据
      </button>
      {modern && (
        <>
          {list}
          {loaded && !cards.length && (
            <p className="my-3">还没有登记客户原问。</p>
          )}
          {canReview(space.role) && !formOpen && (
            <button
              className={secondaryClass}
              onClick={() => {
                setEditing("");
                setFormOpen(true);
              }}
            >
              登记新问题
            </button>
          )}
        </>
      )}
      {canReview(space.role) &&
        (!modern || (formOpen && (!editing || current))) && (
          <>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (offset !== 0 || query !== search.trim()) setClaims([]);
                setOffset(0);
                setQuery(search.trim());
              }}
            >
              <Field label="检索竞品依据">
                <input
                  className={fieldClass}
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </Field>
              <button className={secondaryClass} type="submit" disabled={busy}>
                查找依据
              </button>
            </form>
            {total > 100 && (
              <div className="flex gap-2">
                <button
                  className={secondaryClass}
                  disabled={offset === 0 || busy}
                  onClick={() => {
                    setClaims([]);
                    setOffset((n) => n - 100);
                  }}
                >
                  上一页资料
                </button>
                <button
                  className={secondaryClass}
                  disabled={offset + 100 >= total || busy}
                  onClick={() => {
                    setClaims([]);
                    setOffset((n) => n + 100);
                  }}
                >
                  下一页资料
                </button>
              </div>
            )}
            {(current || modern) && (
              <button
                className={secondaryClass}
                onClick={() => {
                  setEditing("");
                  setFormOpen(false);
                }}
              >
                {current ? "取消修订" : "取消登记"}
              </button>
            )}
            <ProjectForm
              key={
                (current?.id ?? "new") +
                ":" +
                (current?.revision ?? 0) +
                ":" +
                (current?.data.state ?? "")
              }
              busy={busy}
              submit={current ? "保存新修订" : "登记客户异议"}
              fields={[
                {
                  key: "objection",
                  label: "客户问了什么",
                  kind: "textarea",
                  required: true,
                  initial: current?.data.objection,
                },
                {
                  key: "entry_id",
                  label: "可引用的竞品资料（无依据可留空）",
                  initial: original,
                  options: pins.map((pin) => [pin.key, pin.label]),
                },
                {
                  key: "unresolved",
                  label: "尚不能承诺什么，需要向谁核实",
                  kind: "textarea",
                  required: true,
                  initial: current?.data.unresolved,
                },
              ]}
              send={save}
            />
          </>
        )}
      {!modern && list}
    </Panel>
  );
}
