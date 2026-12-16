"use client";
import { useMemo, useState } from "react";
import { Assignee, Opportunity } from "@/lib/api/commercial-business";
import { scopedMemoryApi } from "@/lib/api/commercial-memory";
import { intelligenceApi } from "@/lib/api/intelligence";
import { MemoryPanel } from "./memory-panel";
import { commercialApi, CommercialSpace } from "@/lib/api/commercial";
import { AuthBoundary } from "./use-commercial-action";
import { ProjectServiceCases } from "./project-service-cases";
import { ProjectDelivery } from "./project-delivery";
import { R12BidBook } from "./r12-bid";
import { R12Success } from "./r12-success";
import { R11Pursuit } from "./r11-pursuit";
import { R11Delivery } from "./r11-delivery";
import { ProjectBid } from "./project-bid";
import { R7Sales } from "./r7-sales";
import { R7ServicePanel } from "./r7-service-panel";
import { ProjectReview } from "./project-review";
import { ProjectLibrary } from "./project-library";
import { ProjectPlaybook } from "./project-playbook";
import { OpportunityFirstVisit, VisitCardEvidence } from "./opportunity-first-visit";
import { FirstVisitSheet } from "./first-visit-sheet";
import { Disclosure } from "./r8-radar-ui";
import { ProjectMeetings, ProjectBidDecision } from "./project-meetings";
import { buttonClass, secondaryClass } from "./ui";
import { useWorkspaceNavigation } from "./workspace-navigation";
import { ProjectOverview, ProjectHistory } from "./project-overview";
import { useCommercialRedesign } from "./workbench-edition";
import { CommercialIcon } from "./icons";
import "./project-workspace.css";

export interface ProjectProps extends AuthBoundary {
  persona?: string;
  userId?: string;
  initialAssignmentId?: string;
  initialCaseId?: string;
  onGoReviews?: () => void;
  onRecheckSources?: () => Promise<void>;
  token: string;
  space: CommercialSpace;
  opportunity: Opportunity;
  assignees: Assignee[];
}
const groups = [
  { id: "overview", label: "概览与行动", icon: "board" },
  { id: "presales", label: "售前与投标", icon: "review" },
  { id: "delivery", label: "交付与服务", icon: "handoff" },
  { id: "history", label: "资料与历史", icon: "folder" },
] as const;

const sections = [
  { id: "plan", group: "overview", label: "六卡与行动" },
  { id: "firstVisit", group: "presales", label: "商机首访单" },
  { id: "meetings", group: "presales", label: "拜访准备与记录" },
  { id: "decision", group: "presales", label: "投标决策" },
  { id: "library", group: "history", label: "资料与引用" },
  { id: "memory", group: "history", label: "项目经验" },
  { id: "review", group: "presales", label: "会审与演练", modernLabel: "项目会审" },
  { id: "responseBook", group: "presales", label: "标包响应编审" },
  { id: "successPlan", group: "delivery", label: "客户成功计划" },
  { id: "pursuit", group: "presales", label: "追单推演" },
  { id: "acceptance", group: "delivery", label: "项目验收台账" },
  { id: "competitors", group: "presales", label: "竞品异议" },
  { id: "bid", group: "presales", label: "政策与投标响应", modernLabel: "标包资格与投标响应" },
  { id: "delivery", group: "delivery", label: "交付与服务移交" },
  { id: "service", group: "delivery", label: "工单与回访" },
  { id: "fulfillment", group: "delivery", label: "履约与续约" },
  { id: "coaching", group: "presales", label: "新人首访准备" },
];

export function ProjectTools(props: ProjectProps) {
  const candidate = useCommercialRedesign();
  const { modern, route, go } = useWorkspaceNavigation();
  const [legacyTool, setLegacyTool] = useState<string>(
    props.initialAssignmentId ? "plan" : props.initialCaseId ? "service" : "",
  );
  const scopedMemory = useMemo(() => scopedMemoryApi(props.opportunity.id), [props.opportunity.id]);
  const nestedTool = route.assignmentId
    ? "plan"
    : route.caseId
      ? "service"
      : (route.bidId || route.rowId) && !(candidate && route.section === "overview" && !route.tool)
        ? "bid"
        : "";
  const requested = sections.find((item) => item.id === (route.tool || nestedTool));
  const group = route.section ?? requested?.group ?? "overview";
  const activeGroup = groups.find((item) => item.id === group);
  const grouped = sections.filter((item) => item.group === group);
  const nestedAllowed =
    !nestedTool ||
    nestedTool === requested?.id ||
    (nestedTool === "service" && requested?.id === "fulfillment") ||
    (nestedTool === "bid" && (requested?.id === "coaching" || (requested?.id === "firstVisit" && !!route.rowId)));
  const invalid = Boolean(
    modern &&
    ((requested && requested.group !== group) ||
      !nestedAllowed ||
      (route.rowId && !route.bidId) ||
      [route.assignmentId, route.caseId, route.bidId].filter(Boolean).length > 1),
  );
  const defaultTools: Record<string, string> = { presales: "bid", delivery: "delivery" };
  const section = modern ? (requested?.id ?? defaultTools[group] ?? "") : legacyTool;
  const clearTarget = {
    verificationId: undefined,
    assignmentId: undefined,
    caseId: undefined,
    bidId: undefined,
    rowId: undefined,
  };
  function openTool(id: string) {
    const tool = sections.find((item) => item.id === id);
    if (tool) go({ section: tool.group, tool: id, ...clearTarget });
  }
  const toolButton = (item: (typeof sections)[number], source: string) => (
    <button
      key={item.id}
      type="button"
      className="cu-project-tool"
      aria-current={section === item.id ? "page" : undefined}
      data-return-focus={source + "-" + item.id}
      onClick={(event) => {
        if (source === "index") event.currentTarget.closest("details")?.removeAttribute("open");
        openTool(item.id);
      }}
    >
      {item.modernLabel ?? item.label}
    </button>
  );
  return (
    <div className="space-y-4">
      {modern ? (
        <>
          <div className="cu-project-bar">
            {candidate && (
              <div className="cu-section-choice">
                {activeGroup && <CommercialIcon name={activeGroup.icon} size={16} />}
                <select
                  className="cu-mobile-section"
                  aria-label="选择商机分区"
                  value={group}
                  onChange={(event) => go({ section: event.target.value, tool: undefined, ...clearTarget })}
                >
                  {groups.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select>
              </div>
            )}
            <nav className="cu-project-tabs" aria-label="商机分区">
              {groups.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-current={group === item.id ? "page" : undefined}
                  data-return-focus={"group-" + item.id}
                  onClick={() => go({ section: item.id, tool: undefined, ...clearTarget })}
                >
                  <CommercialIcon name={item.icon} size={16} />
                  {item.label}
                </button>
              ))}
            </nav>
            <details className="cu-project-index">
              <summary>全部工具</summary>
              <div>
                {groups.map((item) => (
                  <section key={item.id}>
                    <h3>{item.label}</h3>
                    {sections
                      .filter((tool) => tool.group === item.id)
                      .map((tool) => toolButton(tool, "index"))}
                  </section>
                ))}
              </div>
            </details>
          </div>
          {!invalid && ((group === "overview" && !section) || (section === "bid" && route.bidId && route.rowId)) && (
            <button type="button" className={buttonClass} data-return-focus="first-visit-direct" onClick={() =>
              go({section:"presales", tool:"firstVisit", ...clearTarget, ...(route.bidId && route.rowId ? {bidId:route.bidId, rowId:route.rowId} : {})})}>
              {route.bidId && route.rowId ? "填写本包首访单" : "填写商机首访单"}
            </button>
          )}
          {invalid ? (
            <p className="cu-panel" role="status">
              该对象与当前分区不匹配。请选择上方分区重新查看。
            </p>
          ) : group === "overview" && !section ? (
            <ProjectOverview {...props} />
          ) : (
            <nav className="cu-project-tool-list" aria-label="当前分区工具">
              {candidate ? <details className="cu-section-tools"><summary>{requested?.modernLabel ?? requested?.label ?? grouped.find(item => item.id === section)?.label ?? "分区工具"} · 切换工具</summary>
                <div>{grouped.map(item => toolButton(item, "tool"))}</div></details> : grouped.map(item => toolButton(item, "tool"))}
            </nav>
          )}
        </>
      ) : (
        <nav className="flex flex-wrap gap-2" aria-label="办理当前商机">
          {sections
            .filter((item) => item.id !== "coaching")
            .map((item) => (
              <button
                key={item.id}
                aria-pressed={section === item.id}
                className={section === item.id ? buttonClass : secondaryClass}
                onClick={() => setLegacyTool(section === item.id ? "" : item.id)}
              >
                {item.label}
              </button>
            ))}
        </nav>
      )}
      {!invalid && (
        <>
          {modern && group === "history" && !section && <ProjectHistory {...props} />}
          {section === "memory" && (
            <MemoryPanel
              {...props}
              key={props.opportunity.id + ":" + props.opportunity.signal_id}
              primarySignalId={props.opportunity.signal_id}
              api={scopedMemory}
              intelligenceApi={intelligenceApi}
              workspaceApi={commercialApi}
              onGoReviews={() => props.onGoReviews?.()}
            />
          )}
          {section === "delivery" && <ProjectDelivery {...props} />}
          {section === "responseBook" && <R12BidBook {...props} />}
          {section === "successPlan" && <R12Success {...props} />}
          {section === "pursuit" && <R11Pursuit {...props} />}
          {section === "acceptance" && <R11Delivery {...props} />}
          {section === "competitors" && <R7Sales {...props} />}
          {section === "fulfillment" && <R7ServicePanel {...props} />}
          {section === "service" && <ProjectServiceCases {...props} />}
          {section === "bid" && <ProjectBid {...props} />}
          {(section === "review" || section === "coaching") && <ProjectReview {...props} />}
          {section === "library" && <ProjectLibrary {...props} />}
          {section === "plan" && <ProjectPlaybook {...props} />}
          {section === "firstVisit" && (route.bidId && route.rowId ? <>
            <FirstVisitSheet key={[props.token,props.opportunity.id,route.bidId,route.rowId].join("/")} {...props} bidId={route.bidId} rowId={route.rowId}/>
            <Disclosure title="六卡与行动依据"><VisitCardEvidence {...props}/></Disclosure>
          </> : <OpportunityFirstVisit key={[props.token,props.opportunity.id,props.persona].join("/")} {...props}/>)}
          {section === "meetings" && <ProjectMeetings {...props} />}
          {section === "decision" && <ProjectBidDecision {...props} />}
        </>
      )}
    </div>
  );
}
