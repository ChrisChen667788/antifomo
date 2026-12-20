"use client";
import {
  useEffect,
  useEffectEvent,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { useIdempotency } from "./use-commercial-action";
import { useWorkspaceUnsaved } from "./workspace-navigation";
import type { TeamPanelProps } from "./r21-shared";
import { FirstVisit } from "./r21-people-visit";
import { ShiftEditor, DutyPlanner, type Shift } from "./r21-people-shifts";
import styles from "./r21-people.module.css";

type Props = Omit<TeamPanelProps, "opportunity">;
type Unit = { name: string; parent_id: string | null };
type Assignment = {
  action: string;
  start?: string;
  end?: string;
  from_id?: string;
};
type Member = {
  shift?: Shift | null;
  user_id: string;
  name: string;
  unit_id: string | null;
  persona: string;
  roles: string[];
  assignments: Record<string, Assignment>;
};
type Directory = {
  escalation?: { user_id: string | null; wait_minutes: number };
  revision: number;
  as_of: string;
  admin: boolean;
  units: Record<string, Unit>;
  members: Member[];
  my_roles: string[];
  members_only: string[];
  history: Array<{
    revision: number;
    action: string;
    at: string;
    actor_id: string;
    role?: string;
    user_id?: string;
    name?: string;
  }>;
};
type Translate = (zh: string, en: string) => string;
type PeopleProps = Props & { oid?: string };
const labels: Record<string, [string, string]> = {
  sales: ["销售", "Sales"],
  sa: ["售前", "Presales"],
  delivery: ["交付", "Delivery"],
  product: ["产品", "Product"],
  service: ["服务", "Service"],
  legal: ["法务", "Legal"],
  finance: ["财务", "Finance"],
  partner: ["渠道", "Partnerships"],
  manager: ["负责人", "Manager"],
};
const actions: Record<string, [string, string]> = {
  shift: ["值班时段", "Shift"],
  escalation: ["升级规则", "Escalation rule"],
  grant: ["增加岗位", "Assign role"],
  delegate: ["限时代岗", "Temporary cover"],
  deny: ["禁止该岗位", "Block role"],
  revoke: ["撤销本级设置", "Remove local rule"],
  scope: ["设置项目范围", "Set project scope"],
  unit: ["新建或调整部门", "Edit department"],
  move: ["调动成员", "Move member"],
  delete_unit: ["删除空部门", "Delete empty department"],
};
const notices: Record<string, [string, string]> = {
  invalid_shift: [
    "请核对工作日和上下班时间。",
    "Check weekdays and working hours.",
  ],
  unknown_zone: ["请输入有效的时区。", "Enter a valid time zone."],
  coordinator_required: [
    "兜底人需要售前或负责人岗位。",
    "Choose someone in presales or management.",
  ],
  cyclic_unit: [
    "请勿将部门移入自身或下级。",
    "A department cannot be moved under itself.",
  ],
  duplicate_unit: [
    "同级部门已重名。",
    "That name already exists at this level.",
  ],
  unit_not_empty: [
    "请先移走成员和下级部门。",
    "Move members and subdepartments first.",
  ],
  delegation_chain: [
    "临时代岗不得转授。",
    "A substitute cannot delegate this role again.",
  ],
  invalid_delegator: [
    "请另选一位原负责人。",
    "Choose a different primary assignee.",
  ],
  delegator_lacks_job: [
    "原负责人不再拥有该岗位。",
    "The primary assignee no longer holds this role.",
  ],
  invalid_window: [
    "请填写有效时段，最长 90 天。",
    "Enter a valid period of up to 90 days.",
  ],
  no_local_assignment: [
    "本级未设置该岗位规则。",
    "There is no local rule to remove.",
  ],
};

function path(units: Record<string, Unit>, id: string | null) {
  const names: string[] = [];
  while (id && units[id] && names.length <= Object.keys(units).length) {
    names.unshift(units[id].name);
    id = units[id].parent_id;
  }
  return names.join(" / ");
}

export function OrganizationPanel(props: Props) {
  return <DirectoryView key={props.token + props.space.space_id} {...props} />;
}
export function PeoplePanel(props: TeamPanelProps) {
  return (
    <DirectoryView
      key={props.token + props.opportunity.id}
      {...props}
      oid={props.opportunity.id}
    />
  );
}

function DirectoryView(props: PeopleProps) {
  const { token, space, oid, lang, onExpired, onForbidden } = props;
  const [data, setData] = useState<Directory>();
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState("");
  const [saved, setSaved] = useState(false);
  const [editing, dirty] = useState(false);
  const [basis, changed] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const requestKey = useIdempotency();
  const release = useWorkspaceUnsaved(editing);
  const t: Translate = (zh, en) => (lang === "zh" ? zh : en);
  const url = oid
    ? "/api/commercial/opportunities/" + encodeURIComponent(oid) + "/staffing"
    : "/api/commercial/spaces/" +
      encodeURIComponent(space.space_id) +
      "/people";
  async function update(change?: Record<string, unknown>) {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    fail("");
    setBusy(true);
    setSaved(false);
    try {
      const body = change
        ? { ...change, expected_revision: data?.revision }
        : null;
      const result = await commercialRequest<Directory>(url, token, {
        signal: current.signal,
        ...(body
          ? {
              method: "POST",
              body: JSON.stringify({
                ...body,
                idempotency_key: requestKey(body),
              }),
            }
          : {}),
      });
      if (current.signal.aborted) return;
      setData(result);
      release();
      dirty(false);
      setSaved(!!change);
    } catch (err) {
      if (current.signal.aborted) return;
      if (err instanceof CommercialApiError) {
        if (err.status === 401 || err.status === 403 || err.status === 404) {
          setData(undefined);
          dirty(false);
          if (err.status === 401) onExpired();
          if (err.status === 403)
            onForbidden(
              err.code === "source_access_denied" ? "source" : undefined,
            );
        }
        fail(
          typeof err.detail === "string" && Object.hasOwn(notices, err.detail)
            ? t(...notices[err.detail])
            : err.status === 409
              ? t(
                  "设置已有变化，请刷新核对。",
                  "Settings changed. Refresh before retrying.",
                )
              : t(
                  "请核对成员、权限及输入。",
                  "Check membership, permissions and input.",
                ),
        );
      } else fail(t("暂时无法读取，请重试。", "Unavailable. Try again."));
    } finally {
      if (!current.signal.aborted) setBusy(false);
    }
  }
  const mount = useEffectEvent(() => {
    void update();
  });
  useEffect(() => {
    const timer = setTimeout(mount, 0);
    return () => {
      clearTimeout(timer);
      controller.current?.abort();
    };
  }, []);
  const job = (value: string) => (labels[value] ? t(...labels[value]) : "—");
  const stamp = (s: string) =>
    new Date(s).toLocaleString(lang === "en" ? "en-GB" : "zh-CN", {
      dateStyle: "medium",
      timeStyle: "short",
    });
  const person = (uid: string) =>
    data?.members.find((m) => m.user_id === uid)?.name ?? "—";
  return (
    <article className={styles.people}>
      <div className={styles.heading}>
        <h2>
          {oid
            ? t("项目分工", "Project team")
            : t("组织与岗位", "Teams and roles")}
        </h2>
        <button
          disabled={busy}
          onClick={() => {
            if (
              !editing ||
              window.confirm(t("放弃本次编辑？", "Discard your changes?"))
            )
              void update();
          }}
        >
          {t("刷新成员", "Reload team")}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">{t("正在核实授权…", "Checking access…")}</p>}
      {saved && (
        <p role="status">
          {t(
            "已保存，请核对生效岗位。",
            "Saved. Check the active roles below.",
          )}
        </p>
      )}
      {data && (
        <>
          <p className="r21-muted">
            {t("我的生效岗位", "My active roles")}　
            {data.my_roles.map(job).join(" · ") || "—"}　{stamp(data.as_of)}
          </p>
          {!!oid && !!data.members_only.length && (
            <p>
              {t("仅限项目成员", "Explicit assignment required")}　
              {data.members_only.map(job).join(" · ")}
            </p>
          )}
          <div className={styles.scroll}>
            <table>
              <thead>
                <tr>
                  <th>{t("人员 / 部门", "Person / Team")}</th>
                  <th>{t("生效岗位", "Active roles")}</th>
                  <th>{t("本级规则", "Local rules")}</th>
                </tr>
              </thead>
              <tbody>
                {data.members.map((row) => (
                  <tr key={row.user_id}>
                    <td>
                      <strong>{row.name}</strong>
                      <br />
                      <small>
                        {path(data.units, row.unit_id) ||
                          t("未分组", "Unassigned")}
                      </small>
                    </td>
                    <td>
                      {row.roles.map((j) => (
                        <span key={j} className={styles.tag}>
                          {job(j)}
                        </span>
                      ))}
                      {!row.roles.length && "—"}
                    </td>
                    <td>
                      {Object.entries(row.assignments).map(([k, a]) => (
                        <div key={k}>
                          {job(k)} · {t(...actions[a.action])}
                          {a.end && a.start && a.from_id && (
                            <small>
                              　{person(a.from_id)} · {stamp(a.start)} –{" "}
                              {stamp(a.end)}
                            </small>
                          )}
                        </div>
                      ))}
                      {!Object.keys(row.assignments).length && "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {oid && (
            <FirstVisit
              props={props}
              url={url}
              members={data.members}
              onVerified={() => changed((v) => v + 1)}
              t={t}
            />
          )}
          {oid && (
            <DutyPlanner
              key={data.revision + "-" + basis}
              url={url}
              t={t}
              props={props}
              person={person}
              admin={data.admin}
            />
          )}
          {data.admin && (
            <>
              <Editor
                key={data.revision}
                data={data}
                t={t}
                job={job}
                oid={oid}
                save={update}
                busy={busy}
                mark={dirty}
              />
              {!oid && (
                <ShiftEditor
                  key={"shift" + data.revision}
                  data={data}
                  busy={busy}
                  mark={dirty}
                  save={update}
                  t={t}
                />
              )}
              {!!data.history.length && (
                <details>
                  <summary>{t("最近变更", "Recent changes")}</summary>
                  <ol>
                    {[...data.history].reverse().map((v) => (
                      <li key={v.revision}>
                        {stamp(v.at)} · {person(v.actor_id)} ·{" "}
                        {t(...actions[v.action])} ·{" "}
                        {v.user_id ? person(v.user_id) : v.name}{" "}
                        {v.role && job(v.role)}
                      </li>
                    ))}
                  </ol>
                </details>
              )}
            </>
          )}
        </>
      )}
    </article>
  );
}

type EditProps = {
  data: Directory;
  t: Translate;
  job: (s: string) => string;
  oid?: string;
  save: (c: Record<string, unknown>) => Promise<void>;
  busy: boolean;
  mark: (b: boolean) => void;
};
function Editor({ data, t, job, oid, save, busy, mark }: EditProps) {
  const [action, choose] = useState(oid ? "grant" : "unit");
  const [who, setWho] = useState(data.members[0]?.user_id ?? "");
  const [unit, setUnit] = useState("");
  const [role, setRole] = useState("sa");
  const [issue, problem] = useState("");
  const teams = Object.keys(data.units)
    .map((id) => ({ id, name: path(data.units, id) }))
    .sort((a, b) => a.name.localeCompare(b.name));
  const teamOptions = teams.map(({ id, name }) => (
    <option key={id} value={id}>
      {name}
    </option>
  ));
  const members = data.members;
  const local = members.find((m) => m.user_id === who)?.assignments[role];
  const needsJob = !["unit", "move", "delete_unit"].includes(action);
  const options = Object.keys(actions)
    .filter((a) => !["shift", "escalation"].includes(a))
    .filter((a) =>
      oid ? !["unit", "move", "delete_unit"].includes(a) : a !== "scope",
    );
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    problem("");
    const fields = new FormData(e.currentTarget);
    const change: Record<string, unknown> = { action };
    for (const [k, v] of fields.entries()) change[k] = v || null;
    if (action === "scope")
      change.members_only = fields.get("members_only") === "yes";
    if (action === "delegate") {
      for (const k of ["start", "end"]) {
        const raw = String(fields.get(k));
        const time = new Date(raw);
        if (!Number.isFinite(+time)) {
          problem(t("请核对代岗时段。", "Check the coverage period."));
          return;
        }
        change[k] = time.toISOString();
      }
    }
    void save(change);
  }
  return (
    <details>
      <summary>
        {oid
          ? t("调整项目岗位与代岗", "Edit project roles and coverage")
          : t("维护部门、岗位和临时代岗", "Manage teams, roles and cover")}
      </summary>
      <form onSubmit={submit} onChange={() => mark(true)}>
        <fieldset className="r21-grid" disabled={busy}>
          <label>
            {t("操作", "Change")}
            <select
              value={action}
              onChange={(e) => {
                choose(e.target.value);
                setUnit("");
                problem("");
              }}
            >
              {options.map((k) => (
                <option key={k} value={k}>
                  {t(...actions[k])}
                </option>
              ))}
            </select>
          </label>
          {!["unit", "delete_unit", "scope"].includes(action) && (
            <label>
              {t("成员", "Member")}
              <select
                required
                name="user_id"
                value={who}
                onChange={(e) => setWho(e.target.value)}
              >
                {members.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.name} · {m.user_id.slice(-6)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {needsJob && (
            <label>
              {t("岗位", "Role")}
              <select
                required
                name="role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                {Object.keys(labels).map((k) => (
                  <option key={k} value={k}>
                    {job(k)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {action === "scope" && (
            <label>
              {t("范围", "Scope")}
              <select
                name="members_only"
                key={role}
                defaultValue={data.members_only.includes(role) ? "yes" : "no"}
              >
                <option value="yes">
                  {t("仅项目明确授权", "Project assignments only")}
                </option>
                <option value="no">
                  {t("继承空间岗位", "Inherit workspace roles")}
                </option>
              </select>
            </label>
          )}
          {action === "delegate" && (
            <>
              <label>
                {t("原负责人", "Primary assignee")}
                <select required name="from_id" key={who + role}>
                  <option value="">{t("请选择", "Select…")}</option>
                  {members
                    .filter((m) => m.user_id !== who && m.roles.includes(role))
                    .map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.name} · {m.user_id.slice(-6)}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                {t("开始（本地时间）", "Start (local time)")}
                <input name="start" type="datetime-local" required />
              </label>
              <label>
                {t("结束（本地时间）", "End (local time)")}
                <input name="end" type="datetime-local" required />
              </label>
            </>
          )}
          {["unit", "move", "delete_unit"].includes(action) && (
            <label>
              {t("部门", "Department")}
              <select
                key={action}
                required={action === "delete_unit"}
                name="unit_id"
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
              >
                <option value="">
                  {action === "unit"
                    ? t("新增部门", "New department")
                    : action === "move"
                      ? t("未分组", "Unassigned")
                      : t("请选择", "Select…")}
                </option>
                {teamOptions}
              </select>
            </label>
          )}
          {action === "unit" && (
            <>
              <label>
                {t("部门名称", "Department name")}
                <input
                  required
                  name="name"
                  key={unit}
                  defaultValue={data.units[unit]?.name ?? ""}
                  maxLength={80}
                />
              </label>
              <label>
                {t("上级部门", "Parent department")}
                <select
                  name="parent_id"
                  key={unit}
                  defaultValue={data.units[unit]?.parent_id ?? ""}
                >
                  <option value="">{t("顶级部门", "Top level")}</option>
                  {teamOptions}
                </select>
              </label>
            </>
          )}
        </fieldset>
        {needsJob && action !== "scope" && (
          <p className="r21-muted">
            {t("本级规则", "Existing rule")}　
            {local ? t(...actions[local.action]) : t("未设置", "None")}
          </p>
        )}
        <p className="r21-muted">
          {action === "revoke"
            ? t(
                "撤销本级规则后，默认或继承岗位可能恢复。彻底停用此岗位请使用禁止。",
                "Removing the rule may restore an inherited role. Use Block role to disable it.",
              )
            : t(
                "项目及空间的禁止规则优先。岗位设置不改变资料原有阅读范围。",
                "Blocks take precedence. Role changes do not grant access to source documents.",
              )}
        </p>
        {issue && <p role="alert">{issue}</p>}
        <button
          className="primary"
          disabled={busy || (action === "revoke" && !local)}
        >
          {t("保存设置", "Save settings")}
        </button>
      </form>
    </details>
  );
}
