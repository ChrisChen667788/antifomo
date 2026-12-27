import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  MigrationApi,
  MigrationCandidate,
  MigrationRow,
} from "@/lib/api/commercial-migrations";
import { CommercialApiError, SpaceRole } from "@/lib/api/commercial";
import { MigrationPanel } from "./migration-panel";

afterEach(cleanup);
const first: MigrationCandidate = {
  source_kind: "report",
  source_id: "report-a",
  title: "研发项目纪要",
  owner_id: "me",
  source_digest: "a".repeat(64),
  authorized: true,
  grant_id: "grant-a",
};
const second: MigrationCandidate = {
  ...first,
  source_kind: "focus_reference",
  source_id: "focus-b",
  title: "拜访安排",
  authorized: false,
  grant_id: null,
};
const row: MigrationRow = { ...first, status: "ready" };
function fixture() {
  const batch = {
    id: "batch-1",
    status: "applied",
    items: [{ ...row, status: "applied" }],
  };
  return {
    candidates: vi.fn().mockResolvedValue({ items: [first, second], total: 2 }),
    grant: vi.fn().mockResolvedValue({}),
    revoke: vi.fn().mockResolvedValue({}),
    batches: vi.fn().mockResolvedValue({ items: [] }),
    batch: vi.fn().mockResolvedValue(batch),
    item: vi.fn(),
    original: vi.fn(),
    preview: vi
      .fn()
      .mockResolvedValue({
        snapshot_digest: "frozen",
        items: [row],
        counts: { ready: 1 },
      }),
    apply: vi.fn().mockResolvedValue(batch),
    withdraw: vi.fn().mockResolvedValue({ ...batch, status: "withdrawn" }),
  } satisfies MigrationApi;
}
function mount(
  api: MigrationApi,
  role: SpaceRole = "owner",
  onForbidden = vi.fn(),
) {
  return render(
    <MigrationPanel
      token="trusted"
      space={{ space_id: "space-a", name: "空间甲", role }}
      userId="me"
      migrations={api}
      onExpired={vi.fn()}
      onForbidden={onForbidden}
    />,
  );
}
describe("商业空间旧资料迁移", () => {
  it("only applies the selection that was previewed and confirms withdrawal", async () => {
    const api = fixture();
    mount(api);
    fireEvent.click(await screen.findByLabelText(first.title));
    fireEvent.click(screen.getByRole("button", { name: /预演所选/ }));
    const selection = {
      items: [{ source_id: first.source_id, source_kind: first.source_kind }],
      purpose: "team_enablement",
      space_id: "space-a",
    };
    await screen.findByRole("heading", { name: "核对预演" });
    await waitFor(() =>
      expect(screen.getByRole("group", { name: "核对预演" })).toHaveFocus(),
    );
    expect(api.preview).toHaveBeenCalledWith("trusted", selection);
    fireEvent.click(screen.getByLabelText(second.title));
    expect(screen.queryByText("提交这一批次")).toBeNull();
    fireEvent.click(screen.getByLabelText(second.title));
    fireEvent.click(screen.getByRole("button", { name: /预演所选/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: "提交这一批次" }),
    );
    await screen.findByRole("heading", { name: "批次明细" });
    await waitFor(() =>
      expect(screen.getByRole("article", { name: "批次明细" })).toHaveFocus(),
    );
    expect(api.apply).toHaveBeenCalledWith("trusted", {
      ...selection,
      snapshot_digest: "frozen",
      idempotency_key: expect.any(String),
    });
    fireEvent.click(screen.getByRole("button", { name: "撤回批次" }));
    expect(api.withdraw).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "确认撤回此批次" }));
    await waitFor(() =>
      expect(api.withdraw).toHaveBeenCalledWith("trusted", "batch-1"),
    );
    await screen.findByText("已收到撤回回执。");
  });
  it("keeps owner operations out of editor/viewer sessions and authorizes a single source explicitly", async () => {
    const api = fixture();
    const view = mount(api, "editor");
    fireEvent.click(
      await screen.findByRole("button", { name: "授权给本空间" }),
    );
    expect(api.grant).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("确认授权给本空间"));
    await waitFor(() =>
      expect(api.grant).toHaveBeenCalledWith("trusted", "space-a", {
        source_kind: second.source_kind,
        source_id: second.source_id,
      }),
    );
    expect(api.batches).toHaveBeenCalledWith("trusted", "space-a");
    expect(screen.queryByRole("button", { name: /预演/ })).toBeNull();
    view.unmount();
    const other = fixture();
    mount(other, "viewer");
    expect(other.candidates).not.toHaveBeenCalled();
    expect(screen.queryByText(first.title)).toBeNull();
  });
  it("opens an authorized snapshot from the team's batch history without exposing owner controls", async () => {
    const api = fixture();
    api.batches.mockResolvedValue({
      items: [{ id: "batch-1", status: "applied" }],
    });
    api.batch.mockResolvedValue({
      id: "batch-1",
      status: "applied",
      items: [{ ...row, id: "item-1", status: "imported" }],
    });
    api.item.mockResolvedValue({
      ...row,
      owner_id: "someone-else",
      snapshot: { title: "记录摘要", content: "已授权的正文" },
    });
    mount(api, "viewer");
    fireEvent.click(
      await screen.findByRole("button", { name: /查看批次 batch-1/ }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "查看迁入资料" }),
    );
    await screen.findByText("已授权的正文");
    expect(api.item).toHaveBeenCalledWith("trusted", "item-1");
    expect(
      screen.queryByRole("link", { name: "在原工作区查看" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "撤回批次" }),
    ).not.toBeInTheDocument();
  });
  it("lets the source owner inspect the live original inside the authenticated workspace", async () => {
    const api = fixture();
    api.original.mockResolvedValue({
      ...second,
      status: "original",
      snapshot: { title: "当前原件", content: "更新过的资料内容" },
    });
    mount(api, "editor");
    const controls = await screen.findAllByRole("button", {
      name: "核对我的原件",
    });
    fireEvent.click(controls[1]);
    await screen.findByText("更新过的资料内容");
    expect(api.original).toHaveBeenCalledWith("trusted", "space-a", {
      source_kind: second.source_kind,
      source_id: second.source_id,
    });
  });
  it("passes revoked access back to the workspace boundary", async () => {
    const api = fixture();
    const forbidden = vi.fn();
    api.candidates.mockRejectedValue(
      new CommercialApiError(403, "permission revoked"),
    );
    mount(api, "owner", forbidden);
    await waitFor(() => expect(forbidden).toHaveBeenCalled());
    expect(screen.queryByText(first.title)).toBeNull();
  });
});

it("keeps filtered selections explicit and jumps to history without changing them", async () => {
  const api = fixture();
  mount(api);
  fireEvent.click(await screen.findByLabelText(first.title));
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "拜访" },
  });
  expect(screen.getByText(/已选资料中有 1 项未显示/)).toBeVisible();
  expect(
    screen.getByRole("button", { name: /预演所选资料（1）/ }),
  ).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "批次记录" }));
  expect(screen.getByRole("group", { name: "迁移记录" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
  expect(screen.getByLabelText(first.title)).toBeChecked();
  expect(api.apply).not.toHaveBeenCalled();
});
