"use client";
import { useState, type FormEvent } from "react";
import { type IntelligenceProps, formatTime } from "./source-panels";
import { ResumePreview, type ResumePreviewData } from "./resume-preview";
import { post, useAuthorizedRead } from "./r8-radar-ui";
import type { GapSummary } from "./coverage-gaps";
import { buttonClass, canEdit, fieldClass, Notice, secondaryClass } from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";
import styles from "./manifest-actions.module.css";

function ContinueTrack({
  auth,
  source,
  track,
}: {
  auth: IntelligenceProps;
  source: string;
  track: string;
}) {
  const root =
    "/api/commercial/spaces/" + encodeURIComponent(auth.space.space_id);
  const route = "/tracks/" + encodeURIComponent(track);
  const read = useAuthorizedRead<{ resume?: ResumePreviewData }>(
    root + "/coverage" + route + "/report?days=7",
    auth.token,
    auth,
  );
  const action = useCommercialAction(auth);
  const preview = read.data?.resume;
  const items =
    preview?.items.filter((entry) => entry.source_id === source) ?? [];
  async function resume(ids: string[]) {
    if (!preview || ids.length !== 1 || ids[0] !== source) return;
    const queued = await action.perform(() =>
      post(root + route + "/runs", auth.token, {
        idempotency_key: "continue-" + preview.token,
        resume: { token: preview.token, source_ids: [source] },
      }),
    );
    if (queued) action.setMessage("已提交该栏目续扫，请稍后刷新覆盖结果。");
    await read.reload();
  }
  return (
    <div>
      <Notice error={read.error || action.error} message={action.message} />
      {preview && items.length > 0 ? (
        <ResumePreview
          key={preview.token}
          data={{ token: preview.token, items }}
          busy={read.busy || action.busy}
          submit={resume}
        />
      ) : (
        read.data && (
          <p>当前没有这个栏目的可用队列。请核对赛道授权或补录原文。</p>
        )
      )}
    </div>
  );
}

const frozen: Record<string, string> = {
  source_changed: "栏目授权版本已变，请重新核对目录",
  paused: "栏目已暂停",
  manual_only: "只获准手工导入",
  robots_disallow: "网站禁止自动读取",
  http_403: "站点拒绝访问",
  http_401: "需要登录",
  source_http_403: "站点拒绝访问",
  source_http_401: "需要登录",
};
export function ManifestActions({
  auth,
  source,
  item,
  refresh,
}: {
  auth: IntelligenceProps;
  source: string;
  item: GapSummary;
  refresh: () => void;
}) {
  const [track, setTrack] = useState("");
  const action = useCommercialAction(auth);
  const key = useIdempotency();
  const { audit, pending } = item;
  if (!audit) return null;
  const tracks = [
    ...new Set(
      [
        ...(pending?.lists ?? []),
        ...(pending?.details ?? []),
        ...item.rows.filter((r) => r.stage === "failed"),
      ]
        .map((t) => t.track_id)
        .filter((id): id is string => !!id),
    ),
  ];
  const missing = item.rows.filter((r) => r.status === "missing");
  const edit = canEdit(auth.space.role);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (field: string) => String(form.get(field) ?? "").trim();
    const data = {
      url: read("url"),
      title: read("title"),
      body: read("body"),
      authorization_ref: read("ref"),
    };
    if (!missing.some((row) => row.url === data.url)) return;
    const result = await action.perform(() =>
      auth.api.importSource(auth.token, source, {
        ...data,
        idempotency_key: key({ ...data, source }),
      }),
    );
    if (result) refresh();
  }
  return (
    <section className={styles.panel} aria-label="栏目核验与补录">
      <p>
        本期目录最近读到正文{" "}
        {audit.last_read_at ? formatTime(audit.last_read_at) : "暂无"}
      </p>
      {audit.frozen_reason ? (
        <p role="status">
          自动读取已冻结 · {frozen[audit.frozen_reason] ?? audit.frozen_reason}
          。请负责人复核授权后更新栏目。
        </p>
      ) : (
        edit &&
        tracks.map((id) => (
          <button
            type="button"
            aria-expanded={track === id}
            key={id}
            className={secondaryClass}
            onClick={() => setTrack(track === id ? "" : id)}
          >
            核对续扫范围 · {id.slice(0, 8)}
          </button>
        ))
      )}
      {edit && !audit.frozen_reason && tracks.includes(track) && (
        <ContinueTrack key={track} auth={auth} source={source} track={track} />
      )}
      {edit && missing.length > 0 && audit.manual_allowed && (
        <details>
          <summary className="cursor-pointer">补录获准使用的原文</summary>
          <form onSubmit={save} className="my-2 grid gap-2">
            <label>
              缺口网址
              <select required name="url" className={fieldClass}>
                {missing.map((row) => (
                  <option key={row.url}>{row.url}</option>
                ))}
              </select>
            </label>
            <label>
              原始标题
              <input className={fieldClass} required name="title" />
            </label>
            <label>
              正文
              <textarea rows={5} className={fieldClass} required name="body" />
            </label>
            <label>
              补录授权依据
              <input className={fieldClass} required name="ref" />
            </label>
            <button className={buttonClass} disabled={action.busy}>
              保存补录，待复核
            </button>
            <Notice error={action.error} />
          </form>
        </details>
      )}
    </section>
  );
}
