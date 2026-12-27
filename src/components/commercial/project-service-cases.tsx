"use client";
import { CommitmentTrace } from "./commitment-trace";
import { DeliveryControl } from "./r9-delivery-control";
import { TeamWork } from "./r8-team-work";
import { useCallback, useEffect, useRef, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import {
  serviceDuration,
  casesApi,
  ServiceCase,
} from "@/lib/api/commercial-service-cases";
import { projectPath } from "@/lib/api/commercial-project";
import type { ProjectProps } from "./project-tools";
import type { Delivery, Handoff } from "./project-delivery-data";
import { ProjectForm } from "./project-form";
import { ServiceContracts, type ContractPin } from "./service-contract-rules";
import { useReturnState, useWorkspaceNavigation } from "./workspace-navigation";
import { CaseClock } from "./service-queue";
import { Coordination } from "./r18-coordination";
import { EscalationBrief } from "./r17-dispatch";
import { serviceState } from "./r22-service-wait";
import { CaseShift } from "./service-shift";
import { CaseEvents } from "./service-case-events";
import { CaseCrm, CaseExpansions, CaseReviews } from "./service-case-followup";
import {
  canReview,
  Field,
  fieldClass,
  Notice,
  Panel,
  secondaryClass,
} from "./ui";
import { useCommercialAction, useIdempotency } from "./use-commercial-action";

export function ProjectServiceCases(
  props: ProjectProps & { initialCaseId?: string },
) {
  return (
    <ServiceWorkspace
      key={[
        props.token,
        props.space.space_id,
        props.userId,
        props.opportunity.id,
        props.initialCaseId,
      ].join(":")}
      {...props}
    />
  );
}

function ServiceWorkspace(props: ProjectProps & { initialCaseId?: string }) {
  const navigation = useWorkspaceNavigation();
  const generation = useRef(0);
  const [contract, setContract] = useState<ContractPin | null>(null);
  const [reviewTransfer, setReviewTransfer] = useState("");
  const { token, space, opportunity: o, assignees, userId } = props;
  const { busy, error, message, setMessage, perform } =
    useCommercialAction(props);
  const idem = useIdempotency();
  const [items, setItems] = useState<ServiceCase[]>([]),
    [projects, setProjects] = useState<Delivery[]>([]);
  const [filter, setFilter] = useReturnState(
      "project-cases-filter-" + o.id,
      "project",
    ),
    [selected, setSelected] = useReturnState(
      "project-cases-current-" + o.id,
      props.initialCaseId ?? "",
    ),
    [freeze, setFreeze] = useState("");
  const [visibleScope, setVisibleScope] = useState<Handoff[]>([]),
    [crmEnabled, setCrmEnabled] = useState(false);
  const base = projectPath(o.id);
  const projectOnly = filter === "project";
  const [locked,setLocked]=useState(false);
  const lastRead=useRef(0);
  const invalidate=useCallback(()=>{generation.current++},[]);
  const blocked=useRef(false);
  const mask=useCallback(()=>{
    generation.current++;
    blocked.current=true;
    setLocked(true);
    setFreeze("");
    setVisibleScope([]);
    setReviewTransfer("");
    setContract(null);
  },[]);
  const load = useCallback(async (quiet=false) => {
    if(!navigator.onLine||document.hidden){mask();return;}
    const stamp = ++generation.current;
    const started=Date.now();
    const request=()=>Promise.all([
        projectOnly ? casesApi.list(token, o.id) : casesApi.queue(token, space.space_id),
        commercialRequest<{items:Delivery[]}>(base+"/delivery-projects",token),
    ]);
    try {
      const res=quiet?{value:await request()}:await perform(request);
      if(stamp!==generation.current)return;
      if(!res||Date.now()-started>22000||!navigator.onLine||document.visibilityState==="hidden"){
        mask();
        if(!res){setItems([]);setProjects([]);}
        return;
      }
      lastRead.current=started;
      blocked.current=false;
      setItems(res.value[0].items);
      setProjects(res.value[1].items);
      setCrmEnabled(res.value[0].crm_write_enabled);
      setLocked(false);
    } catch(error) {
      if(stamp!==generation.current)return;
      mask();
      if(error instanceof CommercialApiError && [401,403,404,410].includes(error.status)){
        setItems([]);setProjects([]);
      }
    }
  }, [perform, token, o.id, space.space_id, base, projectOnly, mask]);
  useEffect(() => {
    let active = true;
    lastRead.current=Date.now();
    void Promise.resolve().then(() => { if (active) return load(); });
    const refresh=()=>{if(active)void load(true);};
    const visible=()=>document.visibilityState==="visible"?refresh():mask();
    const timer=window.setInterval(refresh,17000);
    const deadline=window.setInterval(()=>{if(!blocked.current&&Date.now()-lastRead.current>=23000)mask();},1000);
    window.addEventListener("focus",refresh);
    window.addEventListener("online",refresh);
    window.addEventListener("offline",mask);
    window.addEventListener("pagehide",mask);
    window.addEventListener("pageshow",refresh);
    document.addEventListener("visibilitychange",visible);
    return () => {
      active=false;invalidate();
      window.clearInterval(timer);window.clearInterval(deadline);
      window.removeEventListener("focus",refresh);
      window.removeEventListener("online",refresh);
      window.removeEventListener("offline",mask);
      window.removeEventListener("pagehide",mask);
      window.removeEventListener("pageshow",refresh);
      document.removeEventListener("visibilitychange",visible);
    };
  }, [load,mask,invalidate]);
  useEffect(() => {
    if (!freeze) return;
    let current = true;
    const [id, purpose, revision] = freeze.split("|");
    void perform(() =>
      commercialRequest<{ items: Handoff[] }>(
        base +
          "/delivery-projects/" +
          id +
          "/snapshots/" +
          revision +
          "?purpose=" +
          purpose,
        token,
      ),
    ).then((res) => {
      if (current) setVisibleScope(res?.value.items ?? []);
    });
    return () => {
      current = false;
    };
  }, [freeze, base, perform, token]);
  const rows = items.filter((r) =>
    filter === "project"
      ? r.opportunity_id === o.id
      : filter === "mine"
        ? r.data.owner_id === userId && r.data.state !== "closed"
        : filter === "experience"
          ? r.data.reviews.some(
              (v) => v.status === "approved" && v.scope === "team",
            )
          : true,
  );
  const row = selected ? rows.find((r) => r.id === selected) : rows[0];
  const writable = canReview(space.role);
  const choices = projects.flatMap((p) =>
    Object.entries(p.data.freezes)
      .filter(([k]) => k === "service" || k === "internal")
      .map(([k, fr]) => [
        p.id + "|" + k + "|" + fr.revision,
        p.data.title +
          " · 第 " +
          fr.revision +
          " 版 · " +
          (k === "service" ? "服务" : "内部"),
      ]),
  );
  async function create(f: Record<string, string>) {
    if (!freeze) return false;
    const [delivery_id, purpose, rev] = freeze.split("|");
    const body = {
      ...f,
      delivery_id,
      purpose,
      delivery_revision: Number(rev),
      contract,
      sla_minutes: !contract && f.sla_minutes ? Number(f.sla_minutes) : null,
      contract_ref: !contract && f.contract_ref ? f.contract_ref : null,
      pause_while_waiting: f.pause_while_waiting === "yes",
    };
    const res = await perform(() =>
      casesApi.save(token, o.id, "", {
        ...body,
        idempotency_key: idem({ oid: o.id, ...body }),
      }),
    );
    if (res && !blocked.current) {
      generation.current++;
      setItems((prev) => [
        res.value,
        ...prev.filter((i) => i.id !== res.value.id),
      ]);
      setFilter("project");
      setSelected(res.value.id);
      setMessage("工单已受理。");
    }
    return !!res;
  }
  async function save(endpoint: string, data: Record<string, unknown>) {
    if (!row) return false;
    const body = { expected_revision: row.revision, ...data };
    const res = await perform(() =>
      casesApi.save(token, row.opportunity_id, "/" + row.id + "/" + endpoint, {
        ...body,
        idempotency_key: typeof data.idempotency_key==="string" ? data.idempotency_key : idem({ case: row.id, endpoint, ...body }),
      }),
    );
    if (res && !blocked.current) {
      generation.current++;
      setItems((prev) =>
        prev.map((i) => (i.id === res.value.id ? res.value : i)),
      );
      setMessage("已保存。");
    }
    return !!res;
  }
  const detail = { ...props, busy, save, reload: load };
  return (
    <Panel title="工单与回访">
      {locked ? <div role="status"><p>连接或授权待核，工单内容已隐藏。</p><button type="button" className={secondaryClass} onClick={()=>void load(true)}>重试连接</button></div>:<>
      <TeamWork {...props} domain="renewal" />
      <DeliveryControl {...props} domain="recurrence" openCase={(id) => {
        setFilter("project");
        setSelected(id);
        if (navigation.modern) navigation.go({ tab: "business", section: "delivery", tool: "service", opportunityId: o.id, caseId: id });
      }} />
      <Notice error={error} message={message} />
      <ServiceContracts
        {...props}
        project={o.id}
        editable={space.role === "owner" || space.role === "editor"}
        chosen={contract}
        choose={setContract}
      />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="责任队列">
          <select
            className={fieldClass}
            value={filter}
            onChange={(e) => {
              if (!navigation.canLeave()) return;
              setSelected("");
              setFilter(e.target.value);
            }}
          >
            <option value="project">本商机工单</option>
            <option value="mine">分给我的未结工单</option>
            <option value="all">团队可见工单</option>
            <option value="experience">已审团队经验</option>
          </select>
        </Field>
        <button
          className={secondaryClass}
          disabled={busy}
          onClick={() => void load()}
        >
          刷新工单
        </button>
      </div>
      {writable && (
        <details>
          <summary>从交付范围受理工单</summary>
          {!choices.length ? (
            <p>先在“交付与服务移交”冻结本商机的服务或内部交付版本。</p>
          ) : (
            <Field label="冻结交付版本">
              <select
                className={fieldClass}
                value={freeze}
                onChange={(e) => {
                  setVisibleScope([]);
                  setFreeze(e.target.value);
                }}
              >
                <option value="">选择基线</option>
                {choices.map(([k, n]) => (
                  <option key={k} value={k}>
                    {n}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {freeze && visibleScope.length > 0 && (
            <ProjectForm
              key={freeze}
              busy={busy}
              submit="受理工单"
              fields={[
                {
                  key: "item_id",
                  label: "受影响的交付项",
                  options: visibleScope.map((i) => [i.id, i.title]),
                  required: true,
                },
                { key: "title", label: "问题摘要", required: true },
                { key: "impact", label: "实际影响范围", required: true },
                {
                  key: "owner_id",
                  label: "工单负责人",
                  options: assignees.map((a) => [a.user_id, a.name]),
                  initial: userId,
                  required: true,
                },
                ...(!contract
                  ? ([
                      { key: "contract_ref", label: "合同条款或凭据编号" },
                      {
                        key: "sla_minutes",
                        kind: "number",
                        min: 1,
                        max: 525600,
                        label: "约定处理分钟数（未知留空）",
                      },
                      {
                        key: "calendar",
                        label: "合同时段",
                        options: [
                          ["24x7", "全天连续"],
                          [
                            "weekday_9_18",
                            "周一至五 09–18 时（北京时间，含节假日）",
                          ],
                        ],
                        initial: "24x7",
                      },
                      {
                        key: "pause_while_waiting",
                        label: "等待客户期间",
                        options: [
                          ["yes", "按合同暂停计时"],
                          ["no", "按合同继续计时"],
                        ],
                        initial: "yes",
                      },
                    ] as import("./project-form").ProjectField[])
                  : []),
              ]}
              send={create}
            />
          )}
        </details>
      )}
      {rows.length > 0 ? (
        <Field label="选择工单">
          <select
            className={fieldClass}
            value={row?.id ?? ""}
            onChange={(e) => {
              if (navigation.canLeave()) setSelected(e.target.value);
            }}
          >
            {!row && <option value="">原工单当前不可用，请重新选择</option>}
            {rows.map((r) => (
              <option key={r.id} value={r.id}>
                {r.opportunity_title} · {r.data.title} ·{" "}
                {serviceState(r.data)}
              </option>
            ))}
          </select>
        </Field>
      ) : (
        <p>当前队列暂无工单。</p>
      )}
      </>}
      {row && (
        <div key={row.id} className="mt-4 min-w-0 space-y-4 [overflow-wrap:anywhere]">
          {!locked&&<>
          <header>
            <h3 className="font-semibold">
              {row.data.title} · {serviceState(row.data)}
            </h3>
            <p>{row.data.impact}</p>
            <p>
              负责人 ·{" "}
              {assignees.find((a) => a.user_id === row.data.owner_id)?.name ??
                "已分派成员"}
            </p>
            <p>
              交付依据 · {row.baseline.title} 第 {row.baseline.revision} 版 ·{" "}
              {row.baseline.item}
            </p>
            <p>验收条件 · {row.baseline.acceptance}</p>
            {row.data.contract && (
              <p>
                适用合同 · {row.data.contract_ref} 第{" "}
                {row.data.contract.revision} 版 ·{" "}
                {row.data.pause_while_waiting ? "客户等待按条款核对暂停，内部等待继续计时" : "等待计入时限"}
              </p>
            )}
            {navigation.modern && (
              <CaseClock data={row.data} clocks={row.clocks} />
            )}
            <p>
              {!navigation.modern && (
                <>
                  履约剩余 ·{" "}
                  {row.clocks.remaining_minutes === null
                    ? "合同约定待核"
                    : row.clocks.overdue
                      ? "已超时 " +
                        serviceDuration(Math.abs(row.clocks.remaining_minutes))
                      : serviceDuration(row.clocks.remaining_minutes)}
                </>
              )}
              　工作 {serviceDuration(row.clocks.work_minutes)}　累计等待{" "}
              {serviceDuration(row.clocks.waiting_minutes)}　重开{" "}
              {row.clocks.reopen_count} 次
            </p>
            <p>
              首次响应 ·{" "}
              {row.clocks.first_response_minutes == null
                ? "待响应"
                : serviceDuration(row.clocks.first_response_minutes)}
              　累计待验证 · {serviceDuration(row.clocks.verification_minutes)}
              　首次关闭 ·{" "}
              {row.clocks.first_close_minutes == null
                ? "未关闭"
                : serviceDuration(row.clocks.first_close_minutes)}
            </p>
          </header>
          {navigation.modern && (
            <button
              type="button"
              className={secondaryClass}
              data-return-focus={"contract-" + row.id}
              onClick={() =>
                navigation.go({
                  tab: "business",
                  opportunityId: row.opportunity_id,
                  section: "delivery",
                  tool: "fulfillment",
                  caseId: row.id,
                })
              }
            >
              查看合同履约
            </button>
          )}
          <CommitmentTrace auth={props} oid={row.opportunity_id} cid={row.id} revision={row.revision}/>
          <CaseShift {...detail} row={row} />
          </>}
          {!locked && (
            <EscalationBrief
              key={JSON.stringify([row.id, row.revision, row.handover, row.clocks.response_status, row.clocks.overdue, row.next_visit_status])}
              row={row}
              member={(id) => assignees.find((a) => a.user_id === id)?.name ?? "待核实成员"}
            />
          )}
          {!locked && userId && <Coordination key={JSON.stringify([row.id, row.revision, row.coordination?.state, props.space.role])}
            row={row} userId={userId} people={assignees} busy={busy} writable={writable}
            manager={space.role === "owner"} save={save} />}
          <CaseEvents {...detail} row={row} locked={locked} />
          {!locked&&(writable ? (
            <>
              <CaseReviews
                {...detail}
                row={row}
                onTransfer={setReviewTransfer}
              />
              <CaseExpansions
                {...detail}
                row={row}
                selectedReview={reviewTransfer}
                onClear={() => setReviewTransfer("")}
              />
              <CaseCrm {...detail} row={row} enabled={crmEnabled} />
            </>
          ) : (
            row.data.reviews
              .filter((r) => r.scope === "team" && r.status === "approved")
              .map((r) => (
                <article key={r.id}>
                  <strong>{r.cause}</strong>
                  <p>
                    {r.measure} · {r.verification}
                  </p>
                  <p>适用条件 · {r.conditions}</p>
                </article>
              ))
          ))}
        </div>
      )}
    </Panel>
  );
}
