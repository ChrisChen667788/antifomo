import type { Assignee } from "@/lib/api/commercial-business";

export interface WorkItem {
  id: string;
  owner: string | null;
  lead: string | null;
  title: string;
  revision: number;
  status: string;
  criteria: string;
  prerequisites: string;
  basis: string;
  next: string;
  retest: boolean;
  test: {
    environment: string;
    result: "pass" | "fail";
    at: string;
    version: string;
  } | null;
}
export interface ServiceItem {
  id: string;
  owner: string;
  title: string;
  revision: number;
  state: string;
  reasons: string[];
  share_date: string | null;
  seconds: Record<string, number>;
  owners: Record<string, Record<string, number>>;
  route: { role: string; owner: string | null } | null;
}
export interface Review {
  snapshot: string;
  items: WorkItem[];
  exceptions: {
    item: string;
    field: string;
    effort_days: number | null;
    delay_days: number;
    next: string;
  }[];
  kickoff: {
    blocked_by: string[];
    network: null | {
      cycle: string[];
      blocked: boolean;
      elapsed: number;
      effort: number;
      tasks: {
        item: string;
        earliest: string;
        latest: string;
        slack: number;
        after: string[];
      }[];
    };
  };
  cases: ServiceItem[];
  renewal_blockers: number;
  customer: {
    confirmation: string;
    counts: [string, number][];
    csv: string | null;
  } | null;
  can_export: boolean;
}
export interface PanelProps {
  en: boolean;
  data: Review;
  busy: boolean;
  users: Assignee[];
  name: (id: string | null) => string;
  check: (payload: Record<string, unknown>) => Promise<Review | null>;
}

const names: Record<string, [string, string]> = {
  scope: ["补齐交接范围", "Check scope"],
  acceptor: ["指定验收人", "Name an acceptor"],
  independent: ["验收人与交付负责人需分开", "Use an independent acceptor"],
  prerequisites: ["核对启动条件", "Verify prerequisites"],
  owner: ["补齐在岗负责人", "Check active owners"],
  change: ["处理范围变更", "Resolve scope changes"],
  receive: ["确认交接范围", "Confirm handoff"],
  schedule: ["修正排期", "Adjust plan"],
  measure: ["需实测或复验", "Test or retest"],
  receipt: ["待客户回执", "Awaiting receipt"],
  checked: ["已核对回执", "Receipt checked"],
  confirm: ["待客户重新确认", "Customer confirmation needed"],
  review: ["待内部复核", "Needs internal review"],
  unclosed: ["未关闭", "Open case"],
  pause: ["暂停计时待复核", "Review pause"],
  sla: ["服务超时", "SLA overdue"],
  visit: ["尚待回访", "Follow up"],
  complaint: ["投诉待处理", "Complaint"],
  primary: ["主责", "Primary"],
  backup: ["备岗", "Backup"],
  lead: ["队长", "Team lead"],
  manual: ["需人工协调", "Find cover manually"],
  deliverable: ["交付物", "Deliverable"],
  exclusions: ["排除项", "Exclusion"],
  acceptance_criteria: ["验收条件", "Acceptance criteria"],
  milestone: ["里程碑", "Milestone"],
  open: ["处理中", "In progress"],
  waiting: ["等待中", "Waiting"],
  verifying: ["验证中", "Verifying"],
  closed: ["已关闭", "Closed"],
};
export const label = (key: string, en: boolean) =>
  names[key]?.[en ? 1 : 0] ?? key;
export function memberLabel(id: string | null, users: Assignee[], en: boolean) {
  if (!id) return en ? "Unassigned" : "未指定";
  const user = users.find((row) => row.user_id === id);
  if (!user) return en ? "Member unavailable" : "人员不可用";
  return users.some((row) => row.name === user.name && row.user_id !== id)
    ? user.name + " · " + id.slice(-6)
    : user.name;
}
