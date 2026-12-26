"use client";
import {
  AdminReadState,
  AdminJump,
  AdminPanel,
  AdminEmpty,
  focusAdminPart,
} from "./admin-sections";
import { CommercialIcon } from "./icons";
import css from "./admin-sections.module.css";

import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialSpace } from "@/lib/api/commercial";
import {
  BatchSummary,
  migrationApi,
  MigrationApi,
  MigrationBatch,
  MigrationCandidate,
  MigrationPreview,
  MigrationRow,
  MigrationSelection,
  MigrationSnapshot,
  SourceKind,
  SourceRef,
} from "@/lib/api/commercial-migrations";
import {
  AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";
import { buttonClass, Notice, secondaryClass } from "./ui";

const kindLabels: Record<SourceKind, string> = {
  report: "研报",
  action_card: "行动卡",
  focus_reference: "Focus 参考",
};
const stateLabels: Record<string, string> = {
  ready: "可迁入",
  permission_required: "待来源授权",
  already_imported: "已迁入",
  imported: "已迁入",
  applied: "已迁入",
  withdrawn: "已撤回",
  skipped: "已跳过",
};
const labelState = (value: string) => stateLabels[value] ?? value;
const sourceKey = (item: SourceRef) => item.source_kind + ":" + item.source_id;
const sourceRef = ({ source_kind, source_id }: SourceRef): SourceRef => ({
  source_kind,
  source_id,
});

function Comparison({
  rows,
  onRead,
  busy,
}: {
  rows: MigrationRow[];
  onRead?: (id: string) => void;
  busy?: boolean;
}) {
  return (
    <ul className="divide-y divide-slate-200">
      {rows.map((row) => (
        <li
          key={sourceKey(row)}
          className="flex flex-wrap items-start justify-between gap-2 py-3"
        >
          <div>
            <strong>{row.title ?? kindLabels[row.source_kind]}</strong>
            <p className="text-xs text-slate-500">
              {kindLabels[row.source_kind]} · {row.source_id}
            </p>
            {row.source_digest && (
              <details className="mt-2">
                <summary>查看来源摘要</summary>
                <code className="break-all">{row.source_digest}</code>
              </details>
            )}
            {onRead && row.id && row.status === "imported" && (
              <button
                className={secondaryClass}
                disabled={busy}
                onClick={() => onRead(row.id!)}
              >
                查看迁入资料
              </button>
            )}
          </div>
          <span>{labelState(row.status)}</span>
        </li>
      ))}
    </ul>
  );
}

type Props = AuthBoundary & {
  token: string;
  space: CommercialSpace;
  userId: string;
  migrations?: MigrationApi;
};

export function MigrationPanel({
  token,
  space,
  userId,
  migrations = migrationApi,
  ...boundary
}: Props) {
  const admin = space.role === "owner";
  const canGrant = admin || space.role === "editor";
  const { perform, error, busy, message, setMessage } =
    useCommercialAction(boundary);
  const idempotency = useIdempotency();
  const [candidates, setCandidates] = useState<MigrationCandidate[]>([]);
  const [totalCandidates, setTotalCandidates] = useState(0);
  const [moreBatches, setMoreBatches] = useState(false);
  const [original, setOriginal] = useState<MigrationSnapshot | null>(null);
  const [snapshot, setSnapshot] = useState<MigrationSnapshot | null>(null);
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [search, find] = useState("");
  const [selection, setSelection] = useState<string[]>([]);
  const [preview, setPreview] = useState<MigrationPreview | null>(null);
  const [batch, setBatch] = useState<MigrationBatch | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const batchResult = useRef<HTMLElement>(null);
  const snapshotResult = useRef<HTMLElement>(null);
  const query = useRef<HTMLInputElement>(null);
  function clearSearch() {
    find("");
    setConfirm(null);
    query.current?.focus();
  }
  const inspectButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (batch?.id) focusAdminPart(batchResult.current);
  }, [batch?.id]);
  useEffect(() => {
    if (snapshot) focusAdminPart(snapshotResult.current);
  }, [snapshot]);
  const load = useCallback(async () => {
    const result = await perform(() =>
      Promise.all([
        canGrant
          ? migrations.candidates(token, space.space_id)
          : Promise.resolve({ items: [], total: 0 }),
        migrations.batches(token, space.space_id),
      ]),
    );
    if (result) {
      setCandidates(result.value[0].items);
      setTotalCandidates(result.value[0].total);
      setBatches(result.value[1].items);
      setMoreBatches(result.value[1].items.length === 50);
      setLoaded(true);
    }
  }, [perform, migrations, token, space.space_id, canGrant]);
  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) void load();
    });
    return () => {
      active = false;
    };
  }, [load]);

  const payload: MigrationSelection = {
    space_id: space.space_id,
    purpose: "team_enablement",
    items: candidates
      .filter((item) => selection.includes(sourceKey(item)))
      .map(sourceRef),
  };
  function toggle(item: MigrationCandidate) {
    setPreview(null);
    setConfirm(null);
    const key = sourceKey(item);
    setSelection((prev) =>
      prev.includes(key) ? prev.filter((id) => id !== key) : [...prev, key],
    );
  }
  async function refresh() {
    setPreview(null);
    find("");
    setBatch(null);
    setSnapshot(null);
    setOriginal(null);
    setConfirm(null);
    setSelection([]);
    setLoaded(false);
    setCandidates([]);
    setBatches([]);
    await load();
  }
  async function changeGrant(item: MigrationCandidate) {
    const result = await perform(() =>
      item.authorized && item.grant_id
        ? migrations.revoke(token, space.space_id, item.grant_id)
        : migrations.grant(token, space.space_id, sourceRef(item)),
    );
    if (!result) return;
    await refresh();
  }
  async function inspectSelection() {
    setPreview(null);
    setConfirm(null);
    const result = await perform(() => migrations.preview(token, payload));
    if (result) setPreview(result.value);
  }
  async function applyPreview() {
    if (!preview) return;
    const data = { ...payload, snapshot_digest: preview.snapshot_digest };
    const result = await perform(() =>
      migrations.apply(token, { ...data, idempotency_key: idempotency(data) }),
    );
    if (!result) return;
    setPreview(null);
    setSelection([]);
    setConfirm(null);
    setBatch(result.value);
    await load();
    setMessage("已收到迁移回执，请核对本批明细。");
  }
  async function openBatch(id: string) {
    setBatch(null);
    setSnapshot(null);
    setOriginal(null);
    setConfirm(null);
    const result = await perform(() => migrations.batch(token, id));
    if (result) setBatch(result.value);
  }
  async function withdraw() {
    if (!batch) return;
    const result = await perform(() => migrations.withdraw(token, batch.id));
    if (!result) return;
    setBatch(result.value);
    setSnapshot(null);
    setOriginal(null);
    setConfirm(null);
    setPreview(null);
    setSelection([]);
    await load();
    setMessage("已收到撤回回执。");
  }

  async function readOriginal(item: SourceRef) {
    setOriginal(null);
    const result = await perform(() =>
      migrations.original(token, space.space_id, sourceRef(item)),
    );
    if (result) setOriginal(result.value);
  }
  async function readSnapshot(id: string) {
    setSnapshot(null);
    setOriginal(null);
    const result = await perform(() => migrations.item(token, id));
    if (result) setSnapshot(result.value);
  }
  async function loadMoreCandidates() {
    const result = await perform(() =>
      migrations.candidates(token, space.space_id, candidates.length),
    );
    if (result) {
      setCandidates([
        ...new Map(
          [...candidates, ...result.value.items].map((item) => [
            sourceKey(item),
            item,
          ]),
        ).values(),
      ]);
      setTotalCandidates(result.value.total);
    }
  }
  async function loadMoreBatches() {
    const result = await perform(() =>
      migrations.batches(token, space.space_id, batches.length),
    );
    if (result) {
      setBatches([
        ...new Map(
          [...batches, ...result.value.items].map((item) => [item.id, item]),
        ).values(),
      ]);
      setMoreBatches(result.value.items.length === 50);
    }
  }
  const term = search.trim().toLowerCase();
  const visible = candidates.filter(
    (item) =>
      !term ||
      item.title.toLowerCase().includes(term) ||
      kindLabels[item.source_kind].includes(term),
  );
  const hiddenCount =
    payload.items.length -
    visible.filter((item) => selection.includes(sourceKey(item))).length;
  return (
    <div className="space-y-5" data-admin-page="migration">
      <AdminJump
        label="迁移步骤"
        items={[
          ["source", "来源资料", canGrant],
          ["preview", "预演明细", !!preview],
          ["original", "只读原件", !!original],
          ["batches", "批次记录"],
        ]}
      />
      {loaded ? (
        <Notice error={error} message={message} />
      ) : (
        <AdminReadState error={error} subject="迁移资料" />
      )}
      {canGrant && (
        <AdminPanel
          part="source"
          title="选择来源"
          description={
            admin
              ? "迁入用途为团队项目辅导。勾选资料后先预演，核对来源状态后再提交。"
              : "可将本人资料授权给当前空间，用于团队项目辅导。由空间负责人办理迁入。"
          }
        >
          <div className={css.filterBar}>
            {candidates.length > 0 && (
              <>
                <input
                  type="search"
                  ref={query}
                  onKeyDown={(e) => {
                    if (e.key === "Escape" && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      clearSearch();
                    }
                  }}
                  aria-label="搜索已加载来源"
                  className="cu-field"
                  placeholder="按标题或类型筛选已加载资料"
                  value={search}
                  onChange={(e) => {
                    find(e.target.value);
                    setConfirm(null);
                  }}
                />
                <span>
                  显示 {visible.length} / 已加载 {candidates.length} · 共{" "}
                  {totalCandidates} 项
                </span>
                {search && (
                  <button
                    type="button"
                    className={secondaryClass}
                    onClick={clearSearch}
                  >
                    清除筛选
                  </button>
                )}
              </>
            )}
            <button
              className={secondaryClass}
              disabled={busy}
              onClick={() => void refresh()}
            >
              <CommercialIcon name="refresh" size={15} />
              刷新可用资料
            </button>
          </div>
          {admin && payload.items.length > 0 && (
            <div className={css.stage}>
              <strong>已选 {payload.items.length} / 100 项</strong>
              <button
                type="button"
                className={secondaryClass}
                disabled={busy}
                onClick={() => {
                  const button = inspectButton.current;
                  if (!button) return;
                  if (button.disabled)
                    button.scrollIntoView?.({ block: "center" });
                  else focusAdminPart(button);
                }}
              >
                前往预演操作
              </button>
            </div>
          )}
          {!!hiddenCount && (
            <p className={css.stage} role="status">
              已选资料中有 {hiddenCount} 项未显示，预演将包含全部已选资料。
            </p>
          )}
          {loaded && !candidates.length && (
            <AdminEmpty icon="import" title="当前没有可供迁移的资料。">
              请核对原资料的归属和授权。只有可读资料会显示在这里。
            </AdminEmpty>
          )}
          {candidates.length > 0 && !visible.length && (
            <AdminEmpty icon="search" title="已加载的资料中没有匹配项。">
              清除筛选可查看已加载的全部来源。
            </AdminEmpty>
          )}
          <ul className={css.sources + " divide-y divide-slate-200"}>
            {visible.map((item) => {
              const key = sourceKey(item);
              const verb = item.authorized ? "撤销授权" : "授权给本空间";
              return (
                <li
                  key={key}
                  data-chosen={selection.includes(key)}
                  className="flex flex-wrap items-center justify-between gap-3 py-3"
                >
                  <div>
                    <label className="flex items-center gap-2">
                      {admin && (
                        <input
                          type="checkbox"
                          disabled={busy}
                          checked={selection.includes(key)}
                          onChange={() => toggle(item)}
                        />
                      )}
                      <strong>{item.title}</strong>
                    </label>
                    <small>
                      {kindLabels[item.source_kind]} ·{" "}
                      {item.authorized ? "已获授权" : "待授权"}
                    </small>
                  </div>
                  {item.owner_id === userId && (
                    <button
                      className={secondaryClass}
                      disabled={busy}
                      onClick={() => void readOriginal(item)}
                    >
                      核对我的原件
                    </button>
                  )}
                  {(item.owner_id === userId || (admin && item.authorized)) &&
                    (!item.authorized || item.grant_id) && (
                      <div className="flex flex-wrap gap-2">
                        {confirm === key ? (
                          <>
                            <button
                              disabled={busy}
                              className={buttonClass}
                              onClick={() => void changeGrant(item)}
                            >
                              确认{verb}
                            </button>
                            <button
                              disabled={busy}
                              className={secondaryClass}
                              onClick={() => setConfirm(null)}
                            >
                              取消
                            </button>
                          </>
                        ) : (
                          <button
                            disabled={busy}
                            className={secondaryClass}
                            onClick={() => setConfirm(key)}
                          >
                            {verb}
                          </button>
                        )}
                      </div>
                    )}
                </li>
              );
            })}
          </ul>
          {candidates.length < totalCandidates && (
            <button
              disabled={busy}
              className={secondaryClass}
              onClick={() => void loadMoreCandidates()}
            >
              更多来源资料
            </button>
          )}
          {admin && !!candidates.length && (
            <button
              className={buttonClass}
              disabled={
                busy || !payload.items.length || payload.items.length > 100
              }
              ref={inspectButton}
              onClick={() => void inspectSelection()}
            >
              预演所选资料（{payload.items.length}）
            </button>
          )}
          {payload.items.length > 100 && (
            <p role="alert">每批最多迁入 100 项，请分批选择。</p>
          )}
        </AdminPanel>
      )}
      {preview && (
        <AdminPanel part="preview" title="核对预演" focusOnMount>
          <p className="my-3 text-sm">
            本次预演共 {preview.items.length} 项，可迁入{" "}
            {preview.items.filter((row) => row.status === "ready").length} 项。
          </p>
          <Comparison rows={preview.items} />
          <button
            className={buttonClass}
            disabled={
              busy || !preview.items.some((row) => row.status === "ready")
            }
            onClick={() => void applyPreview()}
          >
            提交这一批次
          </button>
        </AdminPanel>
      )}
      {original && (
        <AdminPanel part="original" title="原资料（只读）" focusOnMount>
          <h3 className="font-semibold">{original.snapshot.title}</h3>
          {original.snapshot.content && (
            <p className="my-2 whitespace-pre-wrap break-words">
              {original.snapshot.content}
            </p>
          )}
          {original.snapshot.report_payload != null && (
            <details>
              <summary>原报告字段</summary>
              <pre className="whitespace-pre-wrap break-all">
                {JSON.stringify(original.snapshot.report_payload, null, 2)}
              </pre>
            </details>
          )}
          {original.snapshot.action_cards_payload != null && (
            <details>
              <summary>原报告关联行动</summary>
              <pre className="whitespace-pre-wrap break-all">
                {JSON.stringify(
                  original.snapshot.action_cards_payload,
                  null,
                  2,
                )}
              </pre>
            </details>
          )}
          <p className="break-all text-xs">
            当前原件摘要 · {original.source_digest}
          </p>
          <button className={secondaryClass} onClick={() => setOriginal(null)}>
            收起原件
          </button>
        </AdminPanel>
      )}
      <AdminPanel part="batches" title="迁移记录">
        {!canGrant && (
          <button
            className={secondaryClass}
            disabled={busy}
            onClick={() => void refresh()}
          >
            <CommercialIcon name="refresh" size={15} />
            刷新批次
          </button>
        )}
        {loaded && !batches.length && (
          <AdminEmpty icon="clock" title="暂无迁移批次。">
            提交迁移后，可在此查看每项资料的处理结果。
          </AdminEmpty>
        )}
        <ul className={css.batches + " space-y-2"}>
          {batches.map((item) => (
            <li key={item.id}>
              <button
                disabled={busy}
                className={secondaryClass}
                aria-pressed={batch?.id === item.id}
                onClick={() => void openBatch(item.id)}
              >
                查看批次 {item.id} · {labelState(item.status)}
              </button>
            </li>
          ))}
        </ul>
        {moreBatches && (
          <button
            className={secondaryClass}
            disabled={busy}
            onClick={() => void loadMoreBatches()}
          >
            更多批次
          </button>
        )}
        {batch && (
          <article
            ref={batchResult}
            tabIndex={-1}
            aria-label="批次明细"
            className="mt-5 border-t border-slate-200 pt-4"
          >
            <h3 className="font-semibold">批次明细</h3>
            <p className="text-sm">
              {batch.id} · {labelState(batch.status)}
            </p>
            <Comparison rows={batch.items} onRead={readSnapshot} busy={busy} />
            {snapshot && (
              <section
                ref={snapshotResult}
                tabIndex={-1}
                aria-label="迁入快照"
                className="my-3 rounded-lg border border-slate-200 p-3"
              >
                <h4 className="font-semibold">{snapshot.snapshot.title}</h4>
                {snapshot.snapshot.content && (
                  <p className="mt-2 whitespace-pre-wrap break-words">
                    {snapshot.snapshot.content}
                  </p>
                )}
                {snapshot.snapshot.report_payload != null && (
                  <details>
                    <summary>报告字段</summary>
                    <pre className="whitespace-pre-wrap break-all">
                      {JSON.stringify(
                        snapshot.snapshot.report_payload,
                        null,
                        2,
                      )}
                    </pre>
                  </details>
                )}
                {snapshot.snapshot.action_cards_payload != null && (
                  <details>
                    <summary>报告关联行动</summary>
                    <pre className="whitespace-pre-wrap break-all">
                      {JSON.stringify(
                        snapshot.snapshot.action_cards_payload,
                        null,
                        2,
                      )}
                    </pre>
                  </details>
                )}
                {snapshot.owner_id === userId && (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => void readOriginal(snapshot)}
                  >
                    核对我的原件
                  </button>
                )}
              </section>
            )}
            {admin &&
              batch.status === "applied" &&
              (confirm === "withdraw" ? (
                <div className="mt-3 space-y-2">
                  <p>撤回后，此批次迁入的资料将停止在团队空间提供。</p>
                  <div className="flex gap-2">
                    <button
                      disabled={busy}
                      className={buttonClass}
                      onClick={() => void withdraw()}
                    >
                      确认撤回此批次
                    </button>
                    <button
                      disabled={busy}
                      className={secondaryClass}
                      onClick={() => setConfirm(null)}
                    >
                      取消
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  disabled={busy}
                  className={secondaryClass}
                  onClick={() => setConfirm("withdraw")}
                >
                  撤回批次
                </button>
              ))}
          </article>
        )}
      </AdminPanel>
    </div>
  );
}
