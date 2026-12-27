"use client";
import { useRef, useState } from "react";
import { commercialRequest } from "@/lib/api/commercial";
import { Disclosure, post, useAuthorizedRead } from "./r8-radar-ui";
import {
  ProjectFieldError,
  ProjectForm,
  type ProjectField,
} from "./project-form";
import { Field, fieldClass, Notice, secondaryClass, WorkStatus } from "./ui";
import {
  type AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";

const roles = { sales: "销售", sa: "售前", delivery: "交付", service: "服务" };
const components = {
  classic: "经典版",
  native: "商业原生版",
  crm: "CRM 外写",
  mobile: "跨设备恢复",
  hybrid: "普通混合检索",
  memos: "MemOS 组织记忆",
  rollout: "正式推广",
};
const states = {
  limited: "限定交接",
  sandbox: "仅限沙箱",
  pending: "待核",
  hold: "暂缓",
  revoked: "已撤销",
  ready: "材料齐备",
};
type Component = keyof typeof components;
type Role = keyof typeof roles;
type Entry = {
  component: Component;
  role: Role;
  state: keyof typeof states;
  missing: string[];
  revision: number;
  build_digest: string;
  reviewer: string;
  review_on: string;
  expires_at: string;
  rollback_to: string;
  scope: string;
  receipt_digests: string[];
  provenance: string;
  digest: string;
  product_line: string;
};
type Board = {
  build_digest: string | null;
  revision: number;
  items: Entry[];
  history: Entry[];
  external_actions: 0;
};
type Props = AuthBoundary & {
  path: string;
  token: string;
  rehearsal: boolean;
  stopped: boolean;
};
const hash = /^[a-f0-9]{64}$/;
const version = /^v?\d{1,4}(?:\.\d{1,4}){1,3}$/;
const date = /^\d{4}-\d{2}-\d{2}$/;
function day(offset: number) {
  const shanghai = new Date().toLocaleDateString("sv-SE", {
    timeZone: "Asia/Shanghai",
  });
  const d = new Date(shanghai + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}
const page = (path: string, build: string) =>
  build ? path + "?" + new URLSearchParams({ build_digest: build }) : path;
const id = (e: Entry) => e.component + "-" + e.role;
const title = (e: Entry) => components[e.component] + " · " + roles[e.role];
function Status({ item: e }: { item: Entry }) {
  const tone =
    e.state === "limited"
      ? "confirmed"
      : e.state === "ready"
        ? "active"
        : e.state === "revoked"
          ? "terminal"
          : "attention";
  return (
    <WorkStatus tone={tone}>
      {states[e.state]}
      {e.missing.length ? " · " + e.missing.length : ""}
    </WorkStatus>
  );
}
function Details({ item: e }: { item: Entry }) {
  return (
    <>
      <p>
        {e.component === "classic" ? "经典产品线" : "商业产品线"} ·{" "}
        {e.revision ? "决定第 " + e.revision + " 版" : "尚未登记"} ·{" "}
        {e.provenance === "rehearsal" || e.provenance === "synthetic"
          ? "合成演练"
          : "按当前凭据核验"}
      </p>
      <p>
        签收或补证人 · {e.reviewer || "待指定"} · 复核 {e.review_on || "待登记"}{" "}
        · 到期 {e.expires_at || "待登记"}
      </p>
      <p>
        范围代码 · {e.scope || "待登记"} · 回退版本 {e.rollback_to || "待登记"}
      </p>
      {e.missing.length ? (
        <div>
          <h5>尚缺依据</h5>
          <ul className="list-disc pl-5">
            {e.missing.map((v, i) => (
              <li key={i}>
                {v.replace(
                  / · (sales|sa|delivery|service)$/,
                  (_, r: Role) => " · " + roles[r],
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p>当前未列缺项。请结合适用范围核对。</p>
      )}
      <details>
        <summary>
          核对版本、决定摘要与 {e.receipt_digests.length} 份回执
        </summary>
        <p className="break-all">版本 · {e.build_digest}</p>
        <p className="break-all">决定 · {e.digest || "尚无"}</p>
        {e.receipt_digests.map((d, i) => (
          <p className="break-all" key={i}>
            回执 {i + 1} · {d}
          </p>
        ))}
      </details>
    </>
  );
}
function download(board: Board, rehearsal: boolean) {
  if (!board.build_digest || !hash.test(board.build_digest)) return;
  // Free text, raw project and reviewer identifiers and account-specific scope codes stay in the workspace.
  const entries = board.items
    .filter(
      (e) =>
        e.build_digest === board.build_digest &&
        Object.hasOwn(components, e.component) &&
        Object.hasOwn(roles, e.role) &&
        Object.hasOwn(states, e.state),
    )
    .map((e) => ({
      component: e.component,
      role: e.role,
      state: e.state,
      registered: e.revision > 0,
      revision: e.revision,
      product_line: e.component === "classic" ? "classic" : "commercial",
      review_on: date.test(e.review_on) ? e.review_on : null,
      expires_at: date.test(e.expires_at) ? e.expires_at : null,
      rollback_to: version.test(e.rollback_to) ? e.rollback_to : null,
      missing_count: e.missing.length,
      receipt_digests: e.receipt_digests.filter((r) => hash.test(r)),
      digest: hash.test(e.digest) ? e.digest : null,
    }));
  const record = {
    purpose: "交接记录，仅供复核，不授予启用或发布权限",
    provenance: rehearsal ? "rehearsal" : "review",
    build_digest: board.build_digest,
    revision: board.revision,
    entries,
    external_actions: 0,
  };
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(record, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download =
    "release-review-" +
    board.build_digest.slice(0, 12) +
    "-r" +
    board.revision +
    ".json";
  a.click();
  setTimeout(URL.revokeObjectURL.bind(URL, url), 1000);
}
function Register({
  item: e,
  stopped,
  revision,
  busy,
  send,
}: {
  item: Entry;
  stopped: boolean;
  revision: number;
  busy: boolean;
  send: (body: Record<string, unknown>) => Promise<boolean>;
}) {
  const fields: ProjectField[] = [
    ...(e.revision && e.state !== "revoked"
      ? [
          {
            key: "action",
            label: "登记类型",
            required: true,
            initial: stopped ? "revoke" : "register",
            options: [
              ...(stopped ? [] : ([["register", "追加登记"]] as const)),
              ["revoke", "撤销原登记"],
            ] as const,
          },
        ]
      : []),
    {
      key: "scope",
      label: "范围代码",
      required: true,
      initial: e.state === "revoked" ? "" : e.scope,
      placeholder: "例如 sandbox-1，勿含项目名或人名",
    },
    {
      key: "rollback_to",
      label: "回退版本号",
      required: true,
      initial: e.rollback_to,
      placeholder: "例如 2.133",
    },
    {
      key: "review_on",
      label: "下次复核日",
      kind: "date",
      required: true,
      initial: day(7),
    },
    {
      key: "expires_at",
      label: "有效期至",
      kind: "date",
      required: true,
      initial: day(30),
    },
  ];
  return (
    <>
      <p>
        请按北京时间在未来 1–30 天内复核，1–90
        天内到期。范围代码不得包含项目或人物信息。登记时按范围重新核验回执。
      </p>
      <ProjectForm
        fields={fields}
        busy={busy}
        submit={stopped ? "仅登记撤销" : "仅登记决定"}
        send={(v) => {
          if (!/^[A-Za-z0-9\u4e00-\u9fff._-]{1,40}$/.test(v.scope))
            throw new ProjectFieldError(
              "scope",
              "限 1–40 个中英文、数字、点、下划线或短横线",
            );
          if (v.action === "revoke" && v.scope !== e.scope)
            throw new ProjectFieldError("scope", "撤销时须沿用原范围代码");
          if (e.state === "revoked" && v.scope === e.scope)
            throw new ProjectFieldError(
              "scope",
              "已撤销的范围需要新候选版本或新范围",
            );
          if (!version.test(v.rollback_to))
            throw new ProjectFieldError(
              "rollback_to",
              "请填写数字版本号，例如 2.133",
            );
          if (v.review_on < day(1) || v.review_on > day(30))
            throw new ProjectFieldError(
              "review_on",
              "复核日期应为未来 1–30 天",
            );
          if (v.expires_at < v.review_on || v.expires_at > day(90))
            throw new ProjectFieldError(
              "expires_at",
              "到期日不能早于复核日或超过 90 天",
            );
          return send({
            ...v,
            action: v.action || "register",
            build_digest: e.build_digest,
            expected_revision: revision,
            role: e.role,
            component: e.component,
          });
        }}
      />
    </>
  );
}
function isComplete(board: Board) {
  return (
    board.items.length ===
      Object.keys(components).length * Object.keys(roles).length &&
    new Set(board.items.map(id)).size === board.items.length &&
    board.items.every(
      (e) =>
        e.build_digest === board.build_digest &&
        Object.hasOwn(components, e.component) &&
        Object.hasOwn(roles, e.role) &&
        Object.hasOwn(states, e.state) &&
        hash.test(e.digest),
    )
  );
}

function Body(props: Props) {
  const path = props.path + "/release-review";
  const [build, setBuild] = useState(""),
    [keyword, setKeyword] = useState(""),
    [selected, select] = useState("native-sales");
  const read = useAuthorizedRead<Board>(page(path, build), props.token, props),
    op = useCommercialAction(props),
    key = useIdempotency();
  const board = read.data;
  const input = keyword.trim().toLowerCase();
  const busy = read.busy || op.busy;
  const serial = useRef(0);
  const valid =
    board &&
    (!build || build === board.build_digest) &&
    (board.build_digest ? isComplete(board) : board.items.length === 0);
  const chosen = valid
    ? board.items.find((e) => id(e) === selected)
    : undefined;
  const send = async (body: Record<string, unknown>) => {
    const done = await op.perform(() =>
      post<Board>(path, props.token, {
        ...body,
        idempotency_key: key([path, body]),
      }),
    );
    if (!done) return false;
    op.setMessage("已登记本次决定，未启用组件或对外发布。");
    if (!build && board?.build_digest) setBuild(board.build_digest);
    else await read.reload(true);
    return true;
  };
  async function save() {
    if (!board?.build_digest) return;
    const request = ++serial.current;
    const fresh = await op.perform(() =>
      commercialRequest<Board>(page(path, board.build_digest!), props.token),
    );
    if (request !== serial.current || document.hidden) return;
    if (!fresh) {
      await read.reload(true);
      return;
    }
    const value = fresh.value;
    if (
      value.revision !== board.revision ||
      value.build_digest !== board.build_digest ||
      !isComplete(value) ||
      value.items.map((i) => i.digest).join() !==
        board.items.map((i) => i.digest).join()
    ) {
      op.setError("凭据或决定已变化，请重新核对后下载");
      await read.reload(true);
      return;
    }
    download(value, props.rehearsal);
  }
  return (
    <>
      <p>
        {props.rehearsal ? "合成演练，无真实签发效力。" : ""}
        各产品线独立核对，工程交接、组件启用和正式推广分别判断。登记不触发调度或外发。
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="候选版本 SHA-256">
          <input
            disabled={busy}
            className={fieldClass}
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder="64 位十六进制摘要"
            spellCheck={false}
          />
        </Field>
        <button
          type="button"
          className={secondaryClass}
          disabled={!hash.test(input) || busy}
          onClick={() => {
            serial.current++;
            op.setError("");
            op.setMessage("");
            if (input === build) void read.reload(true);
            else setBuild(input);
            setKeyword("");
          }}
        >
          核对候选版本
        </button>
        <button
          type="button"
          className={secondaryClass}
          disabled={busy}
          onClick={() => {
            serial.current++;
            op.setMessage("");
            op.setError("");
            setKeyword("");
            if (build) setBuild("");
            else void read.reload(true);
          }}
        >
          查最近版本
        </button>
      </div>
      {input && !hash.test(input) && <p>请输入完整的 64 位 SHA-256 摘要。</p>}
      <Notice error={read.error || op.error} message={op.message} />
      {read.busy && <p role="status">正在核对版本与凭据…</p>}
      {board && !valid && (
        <p role="alert">返回的版本与请求不符，请重新核对。</p>
      )}
      {valid && !board.build_digest && (
        <p>尚无交接登记。输入候选版本摘要，先查看各岗位缺少哪些凭据。</p>
      )}
      {valid && board.build_digest && !input && (
        <>
          <p className="break-all">
            当前版本 · {board.build_digest} · 清单第 {board.revision} 版
          </p>
          <p>
            共 {board.items.length} 项 · 已登记{" "}
            {board.items.filter((e) => e.revision > 0).length} · 限定交接{" "}
            {board.items.filter((e) => e.state === "limited").length} ·
            仅限沙箱 {board.items.filter((e) => e.state === "sandbox").length} · 待核或暂缓{" "}
            {
              board.items.filter(
                (e) => e.state === "pending" || e.state === "hold",
              ).length
            }{" "}
            · 已撤销 {board.items.filter((e) => e.state === "revoked").length}
          </p>
          <details>
            <summary>按岗位查复核期限与缺项</summary>
            {Object.entries(roles).map(([role, label]) => {
              const entries = board.items.filter((e) => e.role === role);
              const urgent = entries.filter(
                (e) =>
                  e.revision &&
                  e.state !== "revoked" &&
                  (e.review_on <= day(7) || e.expires_at <= day(7)),
              );
              const pending = entries.filter(
                (e) => e.missing.length && !urgent.includes(e),
              );
              return (
                <div
                  className="my-2 flex flex-wrap items-center gap-2"
                  key={role}
                >
                  <strong>{label}</strong>
                  <span>七天内或已到期 {urgent.length} 项</span>
                  {[...urgent, ...pending].map((e) => (
                    <button
                      type="button"
                      key={id(e)}
                      className="cu-text-action"
                      disabled={busy}
                      onClick={() => select(id(e))}
                    >
                      {components[e.component]} ·{" "}
                      {urgent.includes(e)
                        ? "复核 " + e.review_on
                        : "缺 " + e.missing.length + " 项"}
                    </button>
                  ))}
                </div>
              );
            })}
          </details>
          <table className="cu-ledger" aria-label="工程交接与组件审阅">
            <thead>
              <tr>
                <th scope="col">交接事项</th>
                {Object.values(roles).map((label) => (
                  <th scope="col" key={label}>
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(components).map(([key, label]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  {Object.entries(roles).map(([role, name]) => {
                    const e = board.items.find(
                      (v) => v.role === role && v.component === key,
                    );
                    return (
                      <td key={role} data-label={name}>
                        {e ? (
                          <button
                            type="button"
                            disabled={busy}
                            className="cu-text-action"
                            aria-label={title(e) + " · " + states[e.state]}
                            aria-pressed={id(e) === selected}
                            onClick={() => {
                              op.setMessage("");
                              op.setError("");
                              select(id(e));
                            }}
                          >
                            <Status item={e} />
                          </button>
                        ) : (
                          "未返回"
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {chosen && (
            <section
              key={[chosen.build_digest, selected, board.revision].join("/")}
              aria-label="当前交接项"
              className="cu-project-card space-y-2 p-3"
            >
              <h4>
                {title(chosen)} · <Status item={chosen} />
              </h4>
              <Details item={chosen} />
              {props.stopped && <p>已停止调度，只可撤销原登记。</p>}
              {(!props.stopped ||
                (chosen.revision > 0 && chosen.state !== "revoked")) && (
                <Register
                  stopped={props.stopped}
                  busy={busy}
                  revision={board.revision}
                  item={chosen}
                  send={send}
                />
              )}
            </section>
          )}
          <button
            type="button"
            disabled={busy}
            className={secondaryClass}
            onClick={save}
          >
            下载脱敏决定单
          </button>
          <p>
            仅下载当前版本，去除人员、范围代码和自由文本。保留状态、凭据摘要与缺项数量。
          </p>
        </>
      )}
      {valid && !input && (
        <details>
          <summary>历史决定（只读） · {board.history.length} 条</summary>
          {board.history.map((e, i) => (
            <article className="border-t py-2" key={e.digest + "-" + i}>
              <h4>
                {title(e)} · {states[e.state]} · {e.build_digest.slice(0, 12)}
              </h4>
              <Details item={e} />
            </article>
          ))}
        </details>
      )}
    </>
  );
}
export function ReleaseReview(props: Props) {
  return (
    <Disclosure title="工程交接与发布审阅">
      <Body key={props.path} {...props} />
    </Disclosure>
  );
}
