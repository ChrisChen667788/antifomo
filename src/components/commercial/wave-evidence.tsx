"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import type { ReviewProps } from "./wave-lab";
import { useReview } from "./wave-data";
import { buttonClass, secondaryClass } from "./ui";
import s from "./wave-lab.module.css";
const WaveScan = dynamic<ReviewProps>(() =>
  import("./wave-scan").then((m) => m.WaveScan),
);
const WaveRuntime = dynamic<ReviewProps>(() =>
  import("./wave-runtime").then((m) => m.WaveRuntime),
);
type Lot = { lot: string; revision: string; count: number };
type Address = {
  document: string;
  ref: string;
  revision: string;
  lot: string;
  expected_text: string;
};
type Hit = {
  address: Address;
  text: string;
  page: number;
  part: number;
  anchor?: {
    address: Address;
    paragraph_digest: string;
    start: number;
    end: number;
  };
  reasons?: Record<string, object>;
  kind?: string;
  cny?: string;
};
type Reply = {
  lots: Lot[];
  hits?: Hit[];
  total?: number;
  offset?: number;
  status?: string;
  conflicts?: string[];
  suggested_any?: number;
  source?: Hit;
  semantic?: boolean;
  expected?: number;
  dictionary?: { version: number; aliases: Record<string, string[]> };
  preview?: { confirmation: string; added: number; removed: number };
  can_restore?: boolean;
  index?: {
    active: boolean;
    complete: number;
    size: number;
    undo: boolean;
    batch: number;
  };
  location?: { status: string; address?: Address };
  difference?: { changed: string[]; added: string[]; removed: string[] };
  calibration?: { hit_at_5: Record<string, number> };
  manifest?: object;
  conversion?: { blocked: number; rows: { address?: Address }[] };
};
function download(value: object) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "evidence-af.ref.2.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const types = {
  keyword: ["关键词", "Keywords"],
  semantic: ["语义", "Semantics"],
  experience: ["已审条款提示", "Approved clause cue"],
};
export function WaveEvidence(props: ReviewProps) {
  const english = props.language === "en";
  const t = (cn: string, en: string) => (english ? en : cn);
  const [tab, setTab] = useState("search");
  return (
    <div className={s.stack}>
      <div
        className={s.actions}
        role="group"
        aria-label={t("核对方式", "Review mode")}
      >
        {[
          ["search", "查原文", "Sources"],
          ["scan", "扫描件复核", "Scans"],
          ["runtime", "推理预检", "Local inference"],
        ].map(([id, cn, en]) => (
          <button
            key={id}
            className={tab === id ? buttonClass : secondaryClass}
            aria-pressed={tab === id}
            onClick={() => setTab(id)}
          >
            {t(cn, en)}
          </button>
        ))}
      </div>
      {tab === "scan" ? (
        <WaveScan {...props} />
      ) : tab === "runtime" ? (
        <WaveRuntime {...props} />
      ) : (
        <Search {...props} />
      )}
    </div>
  );
}
function Search(props: ReviewProps) {
  const api = useReview<Reply>(props, "evidence");
  const [selection, select] = useState("");
  const [role, setRole] = useState("presales");
  const t = (cn: string, en: string) => (props.language === "en" ? en : cn);
  const lots = api.value?.lots ?? [],
    lot = lots.find((l) => l.lot === selection) ?? lots[0];
  return (
    <section className={s.panel}>
      <div className={s.line}>
        <h2>{t("从标包核对原文", "Check the source")}</h2>
        <button
          className={secondaryClass}
          disabled={api.busy}
          onClick={() => void api.request()}
        >
          {t("刷新权限与版本", "Refresh access")}
        </button>
      </div>
      {api.busy ? (
        <p role="status">{t("核对可见范围…", "Checking access…")}</p>
      ) : api.error ? (
        <p role="alert">{api.error}</p>
      ) : lot ? (
        <>
          <div className={s.fields}>
            <label>
              {t("标包", "Lot")}
              <select value={lot.lot} onChange={(e) => select(e.target.value)}>
                {lots.map((l) => (
                  <option key={l.lot} value={l.lot}>
                    {l.lot} · {l.count} {t("条", "clauses")}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("岗位词库", "Dictionary")}
              <select value={role} onChange={(e) => setRole(e.target.value)}>
                {[
                  ["sales", "销售", "Sales"],
                  ["presales", "售前", "Presales"],
                  ["delivery", "交付", "Delivery"],
                  ["service", "服务", "Service"],
                ].map(([value, zh, en]) => (
                  <option key={value} value={value}>
                    {t(zh, en)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <Results
            key={JSON.stringify([lot.lot, lot.revision, role])}
            {...props}
            selected={lot}
            scopeRole={role}
            refresh={() => void api.request()}
          />
        </>
      ) : (
        <p className={s.card}>
          {t(
            "暂无可读条款。请在长标书中完成分卷解析，或让负责人确认标包授权。",
            "No readable clauses. Parse a volume or check your lot access with the owner.",
          )}
        </p>
      )}
    </section>
  );
}

type Task = {
  action: string;
  terms?: string[];
  mode?: string;
  semantic?: boolean;
  offset?: number;
  [k: string]: unknown;
};
function Results(
  props: ReviewProps & {
    selected: Lot;
    scopeRole: string;
    refresh: () => void;
  },
) {
  const t = (cn: string, en: string) => (props.language === "en" ? en : cn);
  const { lot, revision } = props.selected,
    role = props.scopeRole;
  const {
    value: v,
    request,
    busy,
    error,
    failure,
  } = useReview<Reply>(props, "evidence", false);
  const [text, setText] = useState(""),
    [mode, setMode] = useState("all"),
    [semantic, setSemantic] = useState(false);
  const [last, setLast] = useState<Task>({ action: "list" });
  const [word, setWord] = useState(""),
    [alias, setAlias] = useState(""),
    [legacy, setLegacy] = useState("");
  const [confirmation, confirm] = useState<Task>();
  const [expired, expire] = useState(false);
  useEffect(() => {
    void request({ lot, revision, role, action: "list" });
    const hide = () => {
      if (document.visibilityState === "hidden") expire(true);
    };
    const timer = setTimeout(() => expire(true), 300000);
    document.addEventListener("visibilitychange", hide);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      clearTimeout(timer);
    };
  }, [request, lot, revision, role]);
  const send = async (task: Task, write = false) => {
    if (["list", "search", "amounts"].includes(task.action)) setLast(task);
    setImportError(false);
    return request({
      lot,
      revision,
      role,
      ...task,
      ...(write
        ? { expected: v?.expected, idempotency_key: crypto.randomUUID() }
        : {}),
    });
  };
  const terms = text
    .split(/[,，\n]/)
    .map((q) => q.trim())
    .filter(Boolean);
  const query: Task = terms.length
    ? { action: "search", terms, mode, semantic }
    : { action: "list" };
  const summary = v?.index;
  const [importError, setImportError] = useState(false);
  const [target, setTarget] = useState<Hit>();
  async function verify(file?: File) {
    if (!file) return;
    setImportError(false);
    try {
      if (file.size > 8000000) throw new Error();
      const content = JSON.parse(await file.text());
      const context = content.scope ?? content.address ?? content;
      if (
        context.space_id !== props.space.space_id ||
        context.project_id !== props.opportunity.id ||
        context.lot !== lot
      )
        throw new Error();
      if (content.hashes && content.schema === "af.ref.2")
        await send({ action: "compare", hashes: content.hashes });
      else if (content.paragraph_digest)
        await send({ action: "locate", anchor: content });
      else if (content.schema_version === "af.ref.2")
        await send({ action: "open", address: content });
      else throw new Error();
    } catch {
      setImportError(true);
    }
  }
  const offset = v?.offset ?? 0;
  const sources = legacy.trim().split(/\s+/);
  if (expired || [401, 403, 404, 409].includes(failure))
    return (
      <div className={s.warn} role="alert">
        {expired
          ? t("页面已锁定，重新核对权限后可继续。", "Refresh access to resume.")
          : error}{" "}
        <button className={secondaryClass} onClick={props.refresh}>
          {t("重新核对", "Refresh")}
        </button>
      </div>
    );
  return (
    <div className={s.stack} aria-busy={busy}>
      <form
        className={s.stack}
        onSubmit={(e) => {
          e.preventDefault();
          void send(query);
        }}
      >
        <label>
          {t("原文关键词，多个词用逗号分隔", "Keywords, separated by commas")}
          <input
            type="search"
            placeholder={t(
              "如 质保, 验收",
              "For example, warranty, acceptance",
            )}
            maxLength={480}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              confirm(undefined);
            }}
          />
        </label>
        <div className={s.actions}>
          <select
            aria-label={t("组合条件", "Match")}
            style={{ width: "auto" }}
            value={mode}
            onChange={(e) => {
              setMode(e.target.value);
              confirm(undefined);
            }}
          >
            <option value="all">{t("同时包含", "All terms")}</option>
            <option value="any">{t("任一命中", "Any term")}</option>
          </select>
          <label>
            <input
              type="checkbox"
              checked={semantic}
              onChange={(e) => setSemantic(e.target.checked)}
            />
            {t("本地语义辅助", "Local semantics")}
          </label>
          <button className={buttonClass} disabled={busy || terms.length > 12}>
            {t("查找", "Search")}
          </button>
          <button
            type="button"
            className={secondaryClass}
            disabled={busy}
            onClick={() => void send({ action: "amounts" })}
          >
            {t("核对金额", "Compare amounts")}
          </button>
        </div>
      </form>
      {busy && (
        <p role="status">{t("正在核对当前版本…", "Checking this revision…")}</p>
      )}
      {error && <p role="alert">{error}</p>}
      {!busy && !failure && v && (
        <>
          {v.hits && (
            <div className={s.stack}>
              <div role="status" className={s.line}>
                <strong>
                  {v.total
                    ? t("找到 " + v.total + " 条", "Matches · " + v.total)
                    : v.status === "filter_conflict"
                      ? t(
                          "不同条件命中了不同段落",
                          "Terms occur in separate clauses",
                        )
                      : t(
                          "未发现匹配的可读条款",
                          "No matching readable clauses",
                        )}
                </strong>
                {!!v.suggested_any && (
                  <button
                    className={secondaryClass}
                    onClick={() => {
                      setMode("any");
                      void send({ ...last, mode: "any", offset: 0 });
                    }}
                  >
                    {t("改为任一命中", "Match any instead")} · {v.suggested_any}
                  </button>
                )}
              </div>
              {last.semantic && !v.semantic && (
                <p>
                  {t(
                    "本地语义通道未启用或超出 64 条上限，本次使用原文匹配。",
                    "Local semantics unavailable or lot exceeds 64 clauses. Text matching remains active.",
                  )}
                </p>
              )}
              {!!v.conflicts?.length && (
                <p className={s.warn}>
                  {t(
                    "同类金额有差异，需逐条确认",
                    "Conflicting amounts. Check each occurrence.",
                  )}
                </p>
              )}
              {v.hits.map((h, i) => (
                <article className={s.item} key={h.address.ref + i}>
                  <div className={s.line}>
                    <b>
                      {t("卷", "Part")} {h.part} · {t("第 ", "p. ")}
                      {h.page}
                      {t(" 页", "")}
                    </b>
                    <span>
                      {Object.keys(h.reasons ?? {})
                        .map((k) =>
                          t(
                            ...(types[k as keyof typeof types] as [
                              string,
                              string,
                            ]),
                          ),
                        )
                        .join(" · ")}
                    </span>
                  </div>
                  {h.cny && (
                    <strong>
                      {h.kind === "budget"
                        ? t("预算", "Budget")
                        : h.kind === "ceiling"
                          ? t("限价", "Ceiling")
                          : t("已签金额", "Signed")}{" "}
                      · ¥{h.cny}
                    </strong>
                  )}
                  <p>{h.text}</p>
                  <div className={s.actions}>
                    <button
                      className={secondaryClass}
                      onClick={() =>
                        void send({ action: "open", address: h.address })
                      }
                    >
                      {t("核对原段", "Open source")}
                    </button>
                    {h.anchor && (
                      <button
                        className={secondaryClass}
                        onClick={() => download(h.anchor!)}
                      >
                        {t("保存段落定位", "Save paragraph anchor")}
                      </button>
                    )}
                    <button
                      className={secondaryClass}
                      aria-pressed={target?.address.ref === h.address.ref}
                      onClick={() =>
                        setTarget(
                          target?.address.ref === h.address.ref ? undefined : h,
                        )
                      }
                    >
                      {t("选为校准答案", "Mark as relevant")}
                    </button>
                  </div>
                </article>
              ))}
              {Number(v.total) > 12 && (
                <div className={s.line}>
                  <button
                    className={secondaryClass}
                    disabled={!offset}
                    onClick={() => void send({ ...last, offset: offset - 12 })}
                  >
                    {t("上一页", "Previous")}
                  </button>
                  <span>
                    {offset / 12 + 1} / {Math.ceil(Number(v.total) / 12)}
                  </span>
                  <button
                    className={secondaryClass}
                    disabled={offset + 12 >= Number(v.total)}
                    onClick={() => void send({ ...last, offset: offset + 12 })}
                  >
                    {t("下一页", "Next")}
                  </button>
                </div>
              )}
            </div>
          )}
          {v.source && (
            <article className={s.card} role="status">
              <h3>
                {lot} · {t("第 ", "p. ")}
                {v.source.page}
                {t(" 页", "")}
              </h3>
              <p style={{ whiteSpace: "pre-wrap" }}>{v.source.text}</p>
              <div className={s.actions}>
                <button
                  className={secondaryClass}
                  onClick={() => void send(last)}
                >
                  {t("返回结果", "Back to results")}
                </button>
                <button
                  className={secondaryClass}
                  onClick={() => download(v.source!.address)}
                >
                  {t("导出定位信息", "Export citation")}
                </button>
              </div>
            </article>
          )}
        </>
      )}
      {target && (
        <div className={s.card}>
          <p>
            {t("校准题的预期出处", "Expected reference")} · {lot} /{" "}
            {target.part} / {target.page}　{target.text.slice(0, 72)}
          </p>
          <div className={s.actions}>
            <button
              disabled={busy || !terms.length || terms.length > 12}
              className={secondaryClass}
              onClick={() =>
                void send({
                  ...query,
                  action: "evaluate",
                  relevant: [target.address.ref],
                })
              }
            >
              {t("用当前关键词校准", "Check current keywords")}
            </button>
            <button
              className={secondaryClass}
              onClick={() => setTarget(undefined)}
            >
              {t("取消选择", "Clear selection")}
            </button>
          </div>
          {v?.calibration && !busy && !failure && (
            <p role="status">
              {t("本题前五命中", "Top five for this query")} ·{" "}
              {Object.entries(v.calibration.hit_at_5)
                .map(([k, vv]) =>
                  [
                    k === "fusion"
                      ? t("融合", "Fusion")
                      : t(
                          ...(types[k as keyof typeof types] as [
                            string,
                            string,
                          ]),
                        ),
                    k === "semantic" && !v.semantic
                      ? t("未运行", "Not run")
                      : vv
                        ? t("命中", "Hit")
                        : t("未命中", "Miss"),
                  ].join(" "),
                )
                .join(" / ")}
            </p>
          )}
        </div>
      )}
      {summary && (!failure || failure === 422) && (
        <>
          <details>
            <summary>
              {t("个人岗位词库", "My dictionary")} · v{v.dictionary?.version}
            </summary>
            <div className={s.card}>
              {Object.entries(v.dictionary?.aliases ?? {}).map(([k, arr]) => (
                <p key={k}>
                  {k} · {arr.join(", ")}
                </p>
              ))}
              <div className={s.fields}>
                <label>
                  {t("词条", "Term")}
                  <input
                    value={word}
                    maxLength={96}
                    onChange={(e) => {
                      setWord(e.target.value);
                      confirm(undefined);
                    }}
                  />
                </label>
                <label>
                  {t("别名", "Synonyms")}
                  <input
                    value={alias}
                    onChange={(e) => {
                      setAlias(e.target.value);
                      confirm(undefined);
                    }}
                  />
                </label>
              </div>
              <div className={s.actions}>
                <button
                  disabled={busy || !word.trim() || !alias.trim()}
                  className={secondaryClass}
                  onClick={async () => {
                    const task = {
                      action: "preview",
                      terms: terms.length ? terms : [word.trim()],
                      mode,
                      aliases: {
                        ...v.dictionary?.aliases,
                        [word.trim()]: alias
                          .split(/[,，]/)
                          .map((a) => a.trim()),
                      },
                    };
                    const res = await send(task);
                    if (res?.preview)
                      confirm({
                        ...task,
                        action: "save",
                        confirmation: res.preview.confirmation,
                      });
                  }}
                >
                  {t("预览命中变化", "Preview changes")}
                </button>
                {v.can_restore && (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => void send({ action: "rollback" }, true)}
                  >
                    {t("恢复上一版", "Restore previous")}
                  </button>
                )}
                {v.preview && confirmation && (
                  <>
                    <span>
                      +{v.preview.added} / −{v.preview.removed}
                    </span>
                    <button
                      className={buttonClass}
                      disabled={busy}
                      onClick={() => void send(confirmation, true)}
                    >
                      {t("保存本次预览", "Save preview")}
                    </button>
                  </>
                )}
              </div>
            </div>
          </details>
          <details>
            <summary>{t("索引与旧引用", "Index and migration")}</summary>
            <div className={s.stack}>
              <label>
                {t(
                  "核对本标包的定位或清单文件",
                  "Verify a citation or manifest from this lot",
                )}
                <input
                  type="file"
                  accept="application/json,.json"
                  disabled={busy}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    void verify(file);
                  }}
                />
              </label>
              {importError && (
                <p role="alert">
                  {t(
                    "文件无效或范围不符，未导入。",
                    "Invalid file or wrong scope. Nothing imported.",
                  )}
                </p>
              )}
              {!failure && !importError && v.location && (
                <div className={s.actions}>
                  <span role="status">
                    {v.location.status === "exact"
                      ? t("原文一致", "Exact match")
                      : v.location.status === "review_rebase"
                        ? t(
                            "修订已变化，请重新核对",
                            "Revision changed. Review required.",
                          )
                        : t("无法确定唯一原文", "No unique match")}
                  </span>
                  {v.location.address && (
                    <button
                      className={secondaryClass}
                      onClick={() =>
                        void send({
                          action: "open",
                          address: v.location?.address,
                        })
                      }
                    >
                      {t("核对原段", "Open source")}
                    </button>
                  )}
                </div>
              )}
              {!failure && !importError && v.difference && (
                <div className={s.card} role="status">
                  {Object.entries(v.difference).map(([k, a]) => (
                    <p key={k}>
                      {k === "added"
                        ? t("新增", "Added")
                        : k === "removed"
                          ? t("移除", "Removed")
                          : t("变更", "Changed")}{" "}
                      · {a.length}{" "}
                      {a
                        .slice(0, 6)
                        .map((ref) => ref.slice(0, 12))
                        .join(" ")}
                    </p>
                  ))}
                  <button
                    className={secondaryClass}
                    onClick={() => download(v.difference!)}
                  >
                    {t("下载完整差异", "Download full comparison")}
                  </button>
                </div>
              )}
            </div>
            <div className={s.card}>
              <p>
                {summary.active
                  ? t("已启用核对后的索引", "Verified index active")
                  : t("实时读取授权原文", "Reading live sources")}{" "}
                · {t("待切换", "Staged")} {summary.complete}/{summary.size}
              </p>
              <div className={s.actions}>
                <button
                  className={secondaryClass}
                  disabled={busy}
                  onClick={() =>
                    void send(
                      {
                        action:
                          summary.complete === summary.size
                            ? "activate"
                            : "build",
                      },
                      true,
                    )
                  }
                >
                  {summary.complete === summary.size
                    ? t("校验并切换", "Verify and switch")
                    : t("重建下一批", "Build next batch")}
                </button>
                {summary.undo && (
                  <button
                    className={secondaryClass}
                    disabled={busy}
                    onClick={() => void send({ action: "undo" }, true)}
                  >
                    {t("回退索引", "Undo switch")}
                  </button>
                )}
                <button
                  className={secondaryClass}
                  disabled={busy}
                  onClick={async () => {
                    const result = await send({ action: "manifest" });
                    if (result?.manifest) download(result.manifest);
                  }}
                >
                  {t("导出无正文清单", "Export manifest without text")}
                </button>
              </div>
              <label>
                {t("旧文档 SHA-256，每行一个", "Legacy SHA-256, one per line")}
                <textarea
                  value={legacy}
                  onChange={(e) => setLegacy(e.target.value)}
                  rows={2}
                />
              </label>
              <button
                className={secondaryClass}
                disabled={
                  busy ||
                  sources.length > 500 ||
                  !sources.every((i) => /^[a-f0-9]{64}$/.test(i))
                }
                onClick={() =>
                  void send({
                    action: "convert",
                    legacy: sources.map((document) => ({ document })),
                  })
                }
              >
                {t("预演转换", "Preview migration")}
              </button>
              {v.conversion && (
                <div className={s.line}>
                  <p>
                    {t("需人工核对", "Needs review")} · {v.conversion.blocked}
                  </p>
                  <button
                    className={secondaryClass}
                    onClick={() => download(v.conversion!)}
                  >
                    {t("下载结果", "Download report")}
                  </button>
                </div>
              )}
            </div>
          </details>
          {!v.hits && !v.source && (
            <button
              className={secondaryClass}
              disabled={busy}
              onClick={() => void send(last)}
            >
              {t("返回结果", "Back to results")}
            </button>
          )}
        </>
      )}
    </div>
  );
}
