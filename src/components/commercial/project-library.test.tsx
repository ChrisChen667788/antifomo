import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { ProjectLibrary } from "./project-library";
import { libraryApi, LibraryEntry } from "@/lib/api/commercial-library";
import { Opportunity } from "@/lib/api/commercial-business";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("only offers adoption for a selected usable revision and pins that revision", async () => {
  const base = {
    id: "entry",
    revision: 4,
    created_at: "",
    usable: true,
    review_state: "approved",
    data: {
      title: "已审答案",
      body: "可采用的说明",
      product_version: "v1",
      scenario: "方案",
      expires_at: "2027-01-01",
      owner_id: "user",
      approval: "approved",
      usage_scope: "space",
      sources: [],
    },
  } satisfies LibraryEntry;
  vi.spyOn(libraryApi, "read").mockResolvedValue(base);
  vi.spyOn(libraryApi, "list").mockResolvedValue({ items: [base], total: 1 });
  vi.spyOn(libraryApi, "citations").mockResolvedValue({ items: [] });
  vi.spyOn(libraryApi, "gaps").mockResolvedValue({ items: [] });
  const save = vi.spyOn(libraryApi, "cite").mockResolvedValue({
    id: "citation",
    revision: 1,
    created_at: "",
    data: {
      field: "使用范围",
      disposition: "adopted",
      reason: "获准采用",
      owner_id: "user",
      entry_revision: 4,
    },
  });
  render(
    <ProjectLibrary
      token="token"
      space={{ space_id: "s", name: "测试", role: "reviewer" }}
      opportunity={{ id: "o" } as Opportunity}
      assignees={[{ user_id: "user", name: "成员", role: "reviewer" }]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  expect(screen.queryByRole("option", { name: "采用当前选中版本" })).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: /已审答案/ }));
  await screen.findByRole("heading", { name: "已审答案" });
  fireEvent.change(screen.getByLabelText("方案中的具体字段"), {
    target: { value: "使用范围" },
  });
  fireEvent.change(screen.getByLabelText("处理结论"), {
    target: { value: "adopted" },
  });
  fireEvent.change(screen.getByLabelText("业务问题与理由"), {
    target: { value: "获准采用" },
  });
  fireEvent.change(screen.getByLabelText("跟进人"), {
    target: { value: "user" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存字段结论" }));
  await waitFor(() =>
    expect(save).toHaveBeenCalledWith(
      "token",
      "o",
      expect.objectContaining({
        entry_id: "entry",
        entry_revision: 4,
        field: "使用范围",
        disposition: "adopted",
        owner_id: "user",
      }),
    ),
  );
});

it("opens the next page of the maintenance queue and permits editing the expired claim there", async () => {
  const row: LibraryEntry = {
    id: "claim",
    revision: 2,
    created_at: "",
    usable: false,
    review_state: "expired",
    data: {
      title: "伙伴接口",
      body: "已过期的证书",
      product_version: "v2",
      scenario: "适配",
      expires_at: "2026-01-01T00:00:00Z",
      owner_id: "user",
      approval: "approved",
      usage_scope: "project",
      claim_type: "public_fact",
      subject_type: "partner",
      subject_name: "测试伙伴",
      evidence_type: "credential",
      sources: [],
    },
  };
  vi.spyOn(libraryApi, "read").mockResolvedValue(row);
  vi.spyOn(libraryApi, "list").mockResolvedValue({ items: [], total: 0 });
  vi.spyOn(libraryApi, "citations").mockResolvedValue({ items: [] });
  vi.spyOn(libraryApi, "gaps").mockResolvedValue({ items: [] });
  const queue = vi
    .spyOn(libraryApi, "reviewQueue")
    .mockResolvedValueOnce({
      items: [{ ...row, id: "first", data: { ...row.data, title: "第一页" } }],
      total: 2,
    })
    .mockResolvedValueOnce({ items: [row], total: 2 });
  const { intelligenceApi } = await import("@/lib/api/intelligence");
  vi.spyOn(intelligenceApi, "signals").mockResolvedValue([]);
  render(
    <ProjectLibrary
      token="token"
      space={{ space_id: "s", name: "甲", role: "editor" }}
      opportunity={{ id: "o" } as Opportunity}
      assignees={[{ user_id: "user", name: "维护人", role: "editor" }]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "待复核条目" }));
  fireEvent.click(await screen.findByRole("button", { name: "更多条目" }));
  fireEvent.click(await screen.findByRole("button", { name: /伙伴接口/ }));
  expect(queue).toHaveBeenLastCalledWith("token", "s", "o", 1);
  fireEvent.click(await screen.findByRole("button", { name: "修订条目" }));
  expect((screen.getByLabelText("主体类别") as HTMLSelectElement).value).toBe(
    "partner",
  );
  expect((screen.getByLabelText("依据类型") as HTMLSelectElement).value).toBe(
    "credential",
  );
});

it("revises a missing project field in place using the loaded revision", async () => {
  const citation = {
    id: "c",
    revision: 3,
    created_at: "",
    data: {
      field: "部署要求",
      disposition: "missing",
      reason: "待明确",
      owner_id: "user",
    },
  };
  vi.spyOn(libraryApi, "list").mockResolvedValue({ items: [], total: 0 });
  vi.spyOn(libraryApi, "citations").mockResolvedValue({ items: [citation] });
  vi.spyOn(libraryApi, "gaps").mockResolvedValue({ items: [] });
  const revise = vi.spyOn(libraryApi, "reviseCitation").mockResolvedValue({
    ...citation,
    revision: 4,
    data: {
      ...citation.data,
      disposition: "not_applicable",
      reason: "无需部署",
    },
  });
  render(
    <ProjectLibrary
      token="token"
      space={{ space_id: "s", name: "甲", role: "reviewer" }}
      opportunity={{ id: "o" } as Opportunity}
      assignees={[{ user_id: "user", name: "跟进者", role: "reviewer" }]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "修订字段结论" }));
  fireEvent.change(screen.getByLabelText("处理结论"), {
    target: { value: "not_applicable" },
  });
  fireEvent.change(screen.getByLabelText("业务问题与理由"), {
    target: { value: "无需部署" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存字段修订" }));
  await waitFor(() =>
    expect(revise).toHaveBeenCalledWith(
      "token",
      "o",
      "c",
      expect.objectContaining({
        field: "部署要求",
        expected_revision: 3,
        disposition: "not_applicable",
        reason: "无需部署",
      }),
    ),
  );
});

const permissionRow: LibraryEntry = {
  id: "test",
  revision: 2,
  created_at: "",
  usable: true,
  review_state: "approved",
  data: {
    title: "授权摘要",
    body: "仅当前许可可见的答复",
    expires_at: "2099-12-31",
    scenario: "交流",
    product_version: "1",
    owner_id: "owner",
    approval: "approved",
    usage_scope: "space",
    sources: [],
  },
};
it("revalidates the selected text when returning to the workspace", async () => {
  const row = permissionRow;
  vi.spyOn(libraryApi, "list")
    .mockResolvedValueOnce({ items: [row], total: 1 })
    .mockResolvedValue({ items: [], total: 0 });
  const read = vi
    .spyOn(libraryApi, "read")
    .mockResolvedValueOnce(row)
    .mockRejectedValueOnce(new Error("源已撤回"));
  vi.spyOn(libraryApi, "citations").mockResolvedValue({ items: [] });
  vi.spyOn(libraryApi, "gaps").mockResolvedValue({ items: [] });
  render(
    <ProjectLibrary
      token="token"
      space={{ space_id: "s", name: "甲", role: "viewer" }}
      opportunity={{ id: "o" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /授权摘要/ }));
  expect(await screen.findByText(row.data.body)).toBeInTheDocument();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  fireEvent(document, new Event("visibilitychange"));
  await waitFor(() => expect(screen.queryByText(row.data.body)).toBeNull());
  expect(read).toHaveBeenCalledTimes(2);
});

it("covers the selected body while access is pending and ignores an older positive reply", async () => {
  const row = permissionRow;
  let allow!: (entry: LibraryEntry) => void;
  let deny!: (error: Error) => void;
  const slow = new Promise<LibraryEntry>((resolve) => {
    allow = resolve;
  });
  const fresh = new Promise<LibraryEntry>((_, reject) => {
    deny = reject;
  });
  vi.spyOn(libraryApi, "list").mockResolvedValue({ items: [row], total: 1 });
  const read = vi
    .spyOn(libraryApi, "read")
    .mockResolvedValueOnce(row)
    .mockReturnValueOnce(slow)
    .mockReturnValueOnce(fresh);
  vi.spyOn(libraryApi, "citations").mockResolvedValue({ items: [] });
  vi.spyOn(libraryApi, "gaps").mockResolvedValue({ items: [] });
  render(
    <ProjectLibrary
      token="token"
      space={{ space_id: "s", name: "甲", role: "viewer" }}
      opportunity={{ id: "o" } as Opportunity}
      assignees={[]}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /授权摘要/ }));
  expect(await screen.findByText(row.data.body)).toBeVisible();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  fireEvent(document, new Event("visibilitychange"));
  expect(screen.queryByText(row.data.body)).toBeNull();
  expect(screen.getByText("正在核对条目访问权限…")).toBeVisible();
  fireEvent(document, new Event("visibilitychange"));
  expect(read).toHaveBeenCalledTimes(3);
  await act(async () => allow({ ...row }));
  expect(screen.queryByText(row.data.body)).toBeNull();
  await act(async () => deny(new Error("源已撤回")));
  expect(screen.queryByText("正在核对条目访问权限…")).toBeNull();
  expect(screen.queryByText(row.data.body)).toBeNull();
});
