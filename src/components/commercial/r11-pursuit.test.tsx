import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { R11Pursuit } from "./r11-pursuit";
import type { ProjectProps } from "./project-tools";

const evidence = {
  signal_id: "signal",
  revision_id: "rev",
  span_id: "span",
  quote: "客户要求演示接口",
};
const view = {
  revision: 1,
  stage: "lead",
  notice_revision: "rev",
  events: [],
  sources: [evidence],
  submission_at: null,
  blockers: ["eligibility", "capacity", "submission"],
  decision_current: false,
  gap_queue: [],
  plan: null,
  forecast_summary: { count: 1, median: null, spread: null },
  calibration: null,
};
const props = {
  token: "token",
  space: { space_id: "s", role: "editor" },
  opportunity: { id: "opp" },
  assignees: [],
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
} as unknown as ProjectProps;
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("pins the selected opportunity source and revision, and reads back the resulting record", async () => {
  const calls: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init: RequestInit) => {
      expect(path).toMatch(/\/opportunities\/opp\/pursuit$/);
      if (init.method === "POST") {
        const submitted = JSON.parse(String(init.body));
        calls.push(submitted);
        return Response.json({
          ...view,
          revision: 2,
          events: [
            {
              ...submitted,
              evidence,
              at: "2030-01-01T00:00Z",
              actor_id: "user",
              revision: 2,
              id: "event",
            },
          ],
        });
      }
      return Response.json(view);
    }),
  );
  render(<R11Pursuit {...props} />);
  fireEvent.change(await screen.findByLabelText("采购假设"), {
    target: { value: "必须更换系统" },
  });
  fireEvent.change(screen.getByLabelText("什么事实会推翻假设"), {
    target: { value: "客户允许改造既有接口" },
  });
  fireEvent.change(screen.getByLabelText("公告原文"), {
    target: { value: "span" },
  });
  fireEvent.click(screen.getByRole("button", { name: "登记采购假设" }));
  expect(await screen.findByText("办理记录已保存")).toBeInTheDocument();
  expect(calls).toMatchObject([
    { action: "hypothesis", expected_revision: 1, evidence },
  ]);
  expect(screen.getByText("登记采购假设 · 必须更换系统")).toBeInTheDocument();
});
it("keeps sealed predictions and missing clocks visible as pending to a reader", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(view)),
  );
  render(<R11Pursuit {...props} space={{ ...props.space, role: "viewer" }} />);
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "刷新办理记录" })).toBeEnabled(),
  );
  fireEvent.change(screen.getByLabelText("办理主题"), {
    target: { value: "8" },
  });
  expect(await screen.findByText(/提交个人预测后可比较/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "冻结个人预测" }),
  ).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("办理主题"), {
    target: { value: "4" },
  });
  expect(
    screen.getByText(/待核条件.*投标资格.*履约能力.*有效投标截止/),
  ).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("办理主题"), {
    target: { value: "9" },
  });
  expect(screen.getByText(/商机结案后/)).toBeInTheDocument();
});

it("shows a stranded clarification and saves the owner's reassignment reason", async () => {
  const gap = {
    id: "g",
    action: "gap",
    revision: 1,
    at: "2030-06-01T00:00Z",
    actor_id: "old",
    owner_id: "old",
    issue: "验收边界",
    due_at: "2030-06-05T00:00Z",
    overdue: false,
    owner_available: false,
  };
  const initial = { ...view, events: [gap], gap_queue: [gap] };
  const calls: Record<string, unknown>[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === "POST") {
        const body = JSON.parse(String(init.body));
        calls.push(body);
        return Response.json({
          ...initial,
          revision: 2,
          gap_queue: [{ ...gap, owner_id: "new", owner_available: true }],
        });
      }
      return Response.json(initial);
    }),
  );
  render(
    <R11Pursuit
      {...props}
      space={{ ...props.space, role: "owner" }}
      assignees={[{ user_id: "new", name: "新负责人", role: "editor" }]}
    />,
  );
  await screen.findByLabelText("采购假设");
  fireEvent.change(screen.getByLabelText("办理主题"), {
    target: { value: "6" },
  });
  expect(screen.getByText(/原负责人当前无法办理/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("办理动作"), {
    target: { value: "reassign_gap" },
  });
  fireEvent.change(screen.getByLabelText("需改派问题"), {
    target: { value: "g" },
  });
  fireEvent.change(screen.getByLabelText("新澄清负责人"), {
    target: { value: "new" },
  });
  fireEvent.change(screen.getByLabelText("改派原因"), {
    target: { value: "先前负责人离岗" },
  });
  fireEvent.click(screen.getByRole("button", { name: "改派澄清负责人" }));
  await screen.findByText("办理记录已保存");
  expect(calls).toMatchObject([
    {
      action: "reassign_gap",
      expected_revision: 1,
      target: "g",
      owner_id: "new",
      reason: "先前负责人离岗",
    },
  ]);
  expect(screen.queryByText(/原负责人当前无法办理/)).not.toBeInTheDocument();
});
