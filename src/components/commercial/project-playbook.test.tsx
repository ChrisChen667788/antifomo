import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CommercialApiError } from "@/lib/api/commercial";
import type { Opportunity } from "@/lib/api/commercial-business";
import { projectApi, type WorkAssignment } from "@/lib/api/commercial-project";
import { ProjectPlaybook } from "./project-playbook";

vi.mock("./workspace-navigation", async (original) => ({
  ...(await original<typeof import("./workspace-navigation")>()),
  useWorkspaceNavigation: () => ({ modern: true, go: vi.fn() }),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const props = {
  token: "project-session",
  userId: "sales",
  space: { space_id: "team", name: "测试", role: "reviewer" as const },
  opportunity: { id: "opp", owner_id: "sales" } as Opportunity,
  assignees: [{ user_id: "sales", name: "销售", role: "reviewer" }],
  initialAssignmentId: "task",
  onExpired: vi.fn(),
  onForbidden: vi.fn(),
};
const task: WorkAssignment = {
  id: "task",
  opportunity_id: "opp",
  title: "仅授权项目可见的行动",
  weekly_decision: "请核实原条款",
  owner_id: "sales",
  due_at: null,
  status: "open",
  revision: 2,
  in_focus: true,
};
function pendingRead() {
  let resolve!: (data: { items: WorkAssignment[] }) => void;
  const promise = new Promise<{ items: WorkAssignment[] }>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

it("conceals the entire assignment during revalidation, keeps an unchanged draft and drops it after the origin is withdrawn", async () => {
  let hidden = false;
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  const get = vi
    .spyOn(projectApi, "assignments")
    .mockResolvedValue({ items: [task] });
  render(<ProjectPlaybook {...props} />);
  await screen.findByText("周会决议 · 请核实原条款");
  fireEvent.change(screen.getByLabelText("变更理由"), {
    target: { value: "正在准备证据" },
  });

  hidden = true;
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByText(task.title)).not.toBeInTheDocument();
  expect(screen.queryByText("周会决议 · 请核实原条款")).not.toBeInTheDocument();
  expect(screen.queryByDisplayValue("正在准备证据")).not.toBeInTheDocument();
  const stable = pendingRead();
  get.mockReturnValueOnce(stable.promise);
  hidden = false;
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByLabelText("任务名称")).not.toBeInTheDocument();
  await act(async () => stable.resolve({ items: [task] }));
  expect(screen.getByLabelText("变更理由")).toHaveValue("正在准备证据");

  const slow = pendingRead();
  get.mockReturnValueOnce(slow.promise).mockResolvedValueOnce({ items: [] });
  fireEvent(window, new Event("focus"));
  fireEvent(window, new Event("focus"));
  await screen.findByText("当前商机中没有这项可见行动。");
  await act(async () => slow.resolve({ items: [task] }));
  expect(screen.queryByText(task.title)).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "完成任务" }),
  ).not.toBeInTheDocument();
});

it("rereads a conflicting update and replaces the old decision and draft with the newly authorized revision", async () => {
  const newTask = {
    ...task,
    title: "负责人刚调整的行动",
    weekly_decision: "先完成标包核对",
    revision: 3,
  };
  const reload = pendingRead();
  const get = vi
    .spyOn(projectApi, "assignments")
    .mockResolvedValueOnce({ items: [task] })
    .mockReturnValueOnce(reload.promise);
  const patch = vi
    .spyOn(projectApi, "updateAssignment")
    .mockRejectedValue(new CommercialApiError(409, "stale"));
  render(<ProjectPlaybook {...props} />);
  await screen.findByText(task.title);
  fireEvent.change(screen.getByLabelText("任务名称"), {
    target: { value: "基于旧修订的草稿" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
  expect(patch).toHaveBeenCalledWith(
    props.token,
    task.id,
    expect.objectContaining({ expected_revision: 2 }),
  );
  expect(screen.queryByText(task.title)).not.toBeInTheDocument();
  await act(async () => reload.resolve({ items: [newTask] }));
  expect(await screen.findByText("周会决议 · 先完成标包核对")).toBeVisible();
  expect(screen.getByLabelText("任务名称")).toHaveValue(newTask.title);
  expect(
    screen.queryByDisplayValue("基于旧修订的草稿"),
  ).not.toBeInTheDocument();
});
