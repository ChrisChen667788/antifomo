import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi, afterEach } from "vitest";
import type { CommercialApi } from "@/lib/api/commercial";
import { ProfilePanel } from "./profile-panel";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("jumps to optional policy, exposes invalid totals and guards dirty reload", async () => {
  const api = {
    profile: vi.fn().mockResolvedValue({ profile: null, revision: 0 }),
    saveProfile: vi.fn(),
  } as unknown as CommercialApi;
  render(
    <ProfilePanel
      api={api}
      token="private"
      space={{ name: "示例", role: "owner", space_id: "s" }}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  await screen.findByText(/尚未配置/);
  fireEvent.change(screen.getByRole("combobox", { name: "配置分区" }), {
    target: { value: "topics" },
  });
  fireEvent.click(screen.getByRole("button", { name: "前往" }));
  expect(screen.getByText("研究主题与匹配方式")).toHaveFocus();
  fireEvent.keyDown(screen.getByRole("button", { name: "组织与市场" }), {
    key: "End",
  });
  expect(screen.getByRole("button", { name: "前往保存" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "记忆策略" }));
  expect(screen.getByText("允许可选 MemOS 接入")).toBeVisible();
  fireEvent.change(screen.getByLabelText("时机"), { target: { value: "25" } });
  expect(screen.getByText(/需减少 5/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "前往保存" }));
  expect(screen.getByRole("group", { name: "保存配置" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: /检查权重/ }));
  expect(screen.getByText("商机排序权重").closest("h3")).toHaveFocus();
  vi.spyOn(window, "confirm").mockReturnValueOnce(false);
  fireEvent.click(screen.getByText("重新载入配置"));
  expect(screen.getByLabelText("时机")).toHaveValue(25);
  expect(api.profile).toHaveBeenCalledTimes(1);
  expect(api.saveProfile).not.toHaveBeenCalled();
});

it("keeps failed initial reads out of the editor and restores a removed topic before saving", async () => {
  const profile = vi
    .fn()
    .mockRejectedValueOnce(new Error("private storage detail"))
    .mockResolvedValue({ profile: null, revision: 0 });
  const saveProfile = vi.fn();
  render(
    <ProfilePanel
      api={{ profile, saveProfile } as unknown as CommercialApi}
      token="test"
      space={{ space_id: "s", name: "测试", role: "owner" }}
      onExpired={vi.fn()}
      onForbidden={vi.fn()}
    />,
  );
  const failure = await screen.findByRole("alert");
  expect(failure).toHaveTextContent("组织配置读取失败");
  expect(failure).not.toHaveTextContent("private storage detail");
  expect(screen.queryByLabelText("组织名称")).toBeNull();
  fireEvent.click(screen.getByText("重新载入配置"));
  fireEvent.click(await screen.findByText("添加研究主题"));
  fireEvent.change(screen.getByLabelText("主题2名称"), {
    target: { value: "测试方案" },
  });
  fireEvent.change(screen.getByLabelText("主题2关键词"), {
    target: { value: "词条" },
  });
  fireEvent.click(screen.getByText("移除主题 2"));
  expect(screen.queryByLabelText("主题2名称")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "撤销移除" }));
  expect(screen.getByLabelText("主题2名称")).toHaveValue("测试方案");
  expect(screen.getByLabelText("主题2关键词")).toHaveValue("词条");
  expect(saveProfile).not.toHaveBeenCalled();
});
