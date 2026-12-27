import { afterEach, expect, it, vi } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import type { CommercialApi } from "@/lib/api/commercial";
import { MembersPanel, RunsPanel } from "./operations-panels";
afterEach(cleanup);
it("finds an exact member locally, identifies the revoke target and protects owner IDs", async () => {
  const owner = "340c7f63-fdd9-44e3-b210-83e37a183a6b";
  const editor = "e436aaa5-3eec-40ff-ba00-82e4540cbb4e";
  const api = {
    members: vi.fn().mockResolvedValue({
      members: [
        { role: "editor", user_id: editor, name: "Lin Zhou" },
        { role: "owner", user_id: owner },
      ],
    }),
    deleteMember: vi.fn(),
    setMember: vi.fn(),
  } as unknown as CommercialApi;
  render(
    <MembersPanel
      token="local"
      space={{ space_id: "s", name: "测试项目", role: "owner" }}
      api={api}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(await screen.findByText(editor)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "前往设置权限" }));
  expect(screen.getByLabelText("成员用户编号")).toHaveFocus();
  fireEvent.change(screen.getByLabelText("搜索成员"), {
    target: { value: "lin zh" },
  });
  expect(screen.queryByText(owner)).toBeNull();
  fireEvent.change(screen.getByLabelText("筛选空间权限"), {
    target: { value: "editor" },
  });
  fireEvent.keyDown(screen.getByLabelText("搜索成员"), { key: "Escape" });
  expect(screen.getByLabelText("筛选空间权限")).toHaveValue("all");
  expect(screen.getByText(owner)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "撤销权限" }));
  const dialog = screen.getByRole("alertdialog");
  expect(dialog).toHaveTextContent(editor);
  expect(dialog).toHaveTextContent("Lin Zhou");
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(screen.queryByRole("alertdialog")).toBeNull();
  fireEvent.change(screen.getByLabelText("成员用户编号"), {
    target: { value: owner.toUpperCase() },
  });
  expect(screen.getByText("保存成员权限")).toBeDisabled();
  expect(api.members).toHaveBeenCalledTimes(1);
  expect(api.deleteMember).not.toHaveBeenCalled();
  expect(api.setMember).not.toHaveBeenCalled();
});

it("filters runs, identifies a cancellation request and dismisses it without writing", async () => {
  const api = {
    runs: vi.fn().mockResolvedValue([
      { id: "run-01", workflow_key: "本地分析", status: "running" },
      { id: "run-02", workflow_key: "报告校验", status: "succeeded" },
    ]),
    cancelRun: vi.fn(),
  } as unknown as CommercialApi;
  render(
    <RunsPanel
      api={api}
      space={{ space_id: "s", name: "演练", role: "owner" }}
      token="local"
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const status = await screen.findByLabelText("筛选运行状态");
  fireEvent.change(status, { target: { value: "running" } });
  expect(screen.queryByText("报告校验")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "取消任务" }));
  expect(screen.getByText(/即将申请取消 本地分析 · run-01/)).toBeVisible();
  expect(status).toBeDisabled();
  fireEvent.keyDown(screen.getByLabelText("取消原因"), { key: "Escape" });
  expect(status).toBeEnabled();
  expect(api.cancelRun).not.toHaveBeenCalled();
  expect(api.runs).toHaveBeenCalledOnce();
});

it("does not offer permission changes until membership loads and keeps keyboard focus on the same action", async () => {
  const members = vi
    .fn()
    .mockRejectedValueOnce(new Error("network"))
    .mockResolvedValue({
      members: [
        { role: "owner", user_id: "one" },
        { role: "reviewer", user_id: "two" },
        { role: "viewer", user_id: "three" },
      ],
    });
  render(
    <MembersPanel
      api={{ members } as unknown as CommercialApi}
      token="test"
      space={{ space_id: "s", role: "owner", name: "测试" }}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "成员列表读取失败",
  );
  expect(screen.queryByText("保存成员权限")).toBeNull();
  fireEvent.click(screen.getByText("刷新成员"));
  await screen.findByText("three");
  const q = screen.getByLabelText("搜索成员");
  fireEvent.keyDown(q, { key: "ArrowDown" });
  const [a, b] = screen.getAllByText("修改权限");
  expect(a).toHaveFocus();
  fireEvent.keyDown(a, { key: "ArrowDown" });
  expect(b).toHaveFocus();
  fireEvent.keyDown(b, { key: "Escape" });
  expect(q).toHaveFocus();
  fireEvent.change(q, { target: { value: "未命中" } });
  fireEvent.click(screen.getByText("清除筛选"));
  expect(q).toHaveFocus();
  expect(members).toHaveBeenCalledTimes(2);
});
