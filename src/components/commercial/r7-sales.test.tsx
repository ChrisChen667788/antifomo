import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Opportunity } from "@/lib/api/commercial-business";
import { R7Sales } from "./r7-sales";
import { ProjectReview } from "./project-review";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const props = {
  token: "test",
  userId: "sa",
  persona: "sa",
  space: { space_id: "s", role: "editor" as const, name: "测试" },
  opportunity: { id: "opp", signal_id: "sig" } as Opportunity,
  assignees: [{ user_id: "sa", name: "售前工程师", role: "editor" as const, persona: "sa" }],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
function reply(json: unknown) {
  return new Response(JSON.stringify(json), { status: 200 });
}

it("pins the selected reviewed claim and clears withdrawn evidence on recheck", async () => {
  let retired = false;
  const posted: Record<string, unknown>[] = [];
  const claim = {
    id: "ref",
    revision: 2,
    usable: true,
    data: {
      subject_name: "示例厂商",
      subject_type: "competitor",
      claim_type: "public_fact",
      title: "离线工作集",
    },
  };
  const supported = {
    id: "card",
    revision: 1,
    data: {
      state: "supported",
      objection: "离线时能否用本地索引？",
      unresolved: "需核对许可范围",
      entry_id: "ref",
      entry_revision: 2,
      basis: {
        title: "离线工作集",
        subject: "示例厂商",
        scope: "演示环境",
        limitations: "线下演示",
        body: "仅承诺本地索引",
        product_version: "4",
        expires_at: "2099-12-01T00:00:00Z",
        sources: [{ quote: "本地索引已核实" }],
      },
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string, opt: RequestInit) => {
      const path = new URL(u).pathname;
      if (path.endsWith("/capability-claims"))
        return reply({ items: retired ? [] : [claim], total: retired ? 0 : 1 });
      if (opt?.method === "POST") {
        posted.push(JSON.parse(String(opt.body)));
        return reply(supported);
      }
      return reply({
        items: retired ? [{ id: "card", revision: 1, data: { state: "needs_review", basis: null } }] : [],
      });
    }),
  );
  render(<R7Sales {...props} />);
  const option = await screen.findByRole("option", { name: /示例厂商/ });
  fireEvent.change(screen.getByLabelText("客户问了什么"), { target: { value: "离线时能否用本地索引？" } });
  fireEvent.change(screen.getByLabelText("可引用的竞品资料（无依据可留空）"), {
    target: { value: option.getAttribute("value") },
  });
  fireEvent.change(screen.getByLabelText("尚不能承诺什么，需要向谁核实"), {
    target: { value: "需核对许可范围" },
  });
  fireEvent.click(screen.getByRole("button", { name: "登记客户异议" }));
  await screen.findByText("仅承诺本地索引");
  expect(posted[0]).toMatchObject({ entry_id: "ref", entry_revision: 2, unresolved: "需核对许可范围" });
  retired = true;
  fireEvent.click(screen.getByRole("button", { name: "重新核对依据" }));
  await screen.findByText("重新选取有效依据后再答复。");
  expect(screen.queryByText("仅承诺本地索引")).toBeNull();
});

it("submits a specific rehearsal gap, reflection, assignee and time", async () => {
  const base = {
    id: "session",
    revision: 1,
    data: {
      trainee_id: "sa",
      role: "sa",
      scenario: "first_meeting",
      targets: [{ key: "interface", question: "目标接口版本？" }],
      gaps: [{ key: "interface", question: "目标接口版本？" }],
      answers: {},
      manager_comments: [],
      materials: [],
    },
  };
  const posts: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string, opt: RequestInit) => {
      const url = new URL(u);
      if (url.pathname.endsWith("/coaching/sessions")) return reply({ items: [base] });
      if (url.pathname.endsWith("/coaching")) return reply(base.data);
      if (url.pathname.endsWith("/signals/sig")) return reply({ id: "sig", spans: [] });
      if (url.pathname.endsWith("/session/debrief")) {
        const body = JSON.parse(String(opt.body));
        posts.push(body);
        return reply({ ...base, revision: 2, data: { ...base.data, debriefs: [body] } });
      }
      return reply({ items: [] });
    }),
  );
  render(<ProjectReview {...props} />);
  const gap = await screen.findByLabelText("本次漏问的问题");
  fireEvent.change(gap, { target: { value: "interface" } });
  fireEvent.change(screen.getByLabelText("当时漏问了什么，如何改问"), {
    target: { value: "需拿到客户的接口说明" },
  });
  fireEvent.change(screen.getByLabelText("下次向谁核实什么"), { target: { value: "与 IT 部门核实" } });
  fireEvent.change(screen.getByLabelText("跟进责任人"), { target: { value: "sa" } });
  fireEvent.change(screen.getByLabelText("跟进期限"), { target: { value: "2099-04-03T11:30" } });
  // The session is deliberately collapsed in the history list.
  fireEvent.click(screen.getByText(/个待补问题/));
  fireEvent.click(screen.getByRole("button", { name: "保存复盘并分派待办" }));
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0]).toMatchObject({
    gap_key: "interface",
    owner_id: "sa",
    expected_revision: 1,
    reflection: "需拿到客户的接口说明",
  });
  expect(posts[0].due_at).toBe(new Date("2099-04-03T11:30").toISOString());
  expect(await screen.findByText("需拿到客户的接口说明")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "保存复盘并分派待办" })).toBeNull();
});

it("only offers acknowledgement to the current assignee after reassignment", async () => {
  const data = {
    question: "是否需补证",
    status: "decided",
    requested_roles: ["sales", "sa"],
    opinions: [],
    decision_owner_id: "sales",
    show_discussion: false,
    decision: {
      choice: "adopt",
      reason: "由售前核实",
      next_action: "索取接口标准",
      action_owner_id: "sales",
      assignment_id: "assignment",
      current_owner_id: "sa",
      assignment_status: "open",
      current_acknowledged: false,
      dissent_resolution: "先小范围验证",
    },
  };
  const posts: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string, opt: RequestInit) => {
      const url = new URL(u);
      if (url.pathname.endsWith("/decision-reviews"))
        return reply({ items: [{ id: "review", revision: 6, data }] });
      if (url.pathname.endsWith("/review/acknowledge")) {
        posts.push(JSON.parse(String(opt.body)));
        return reply({
          id: "review",
          revision: 7,
          data: { ...data, decision: { ...data.decision, current_acknowledged: true } },
        });
      }
      if (url.pathname.endsWith("/coaching"))
        return reply({ targets: [], materials: [], manager_comments: [] });
      if (url.pathname.endsWith("/signals/sig")) return reply({ id: "sig", spans: [] });
      return reply({ items: [] });
    }),
  );
  render(<ProjectReview {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: "确认承接行动" }));
  await screen.findByText(/已确认承接/);
  expect(posts[0]).toMatchObject({ expected_revision: 6 });
  expect(screen.queryByRole("button", { name: "确认承接行动" })).toBeNull();
});
