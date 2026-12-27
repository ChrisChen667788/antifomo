import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ResearchConsolePanel } from "./research-console-panel";

const api = vi.hoisted(() => ({
  listResearchConversations: vi.fn(),
  createResearchConversation: vi.fn(),
}));
vi.mock("@/lib/api", () => api);
vi.mock("@/components/settings/app-preferences-provider", () => ({
  useAppPreferences: () => ({ t: (_: string, fallback: string) => fallback }),
}));

afterEach(cleanup);

it("distinguishes an unavailable list from an empty list and handles a failed create", async () => {
  api.listResearchConversations.mockRejectedValueOnce(new Error("private SQL")).mockResolvedValue([]);
  api.createResearchConversation.mockRejectedValueOnce(new Error("private SQL"));
  render(<ResearchConsolePanel />);
  expect(await screen.findByRole("alert")).toHaveTextContent("无法读取研究对话");
  expect(screen.queryByText(/当前还没有研究对话/)).toBeNull();
  expect(screen.queryByText(/private SQL/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "刷新" }));
  expect(await screen.findByText(/当前还没有研究对话/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "新建对话" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("暂时无法新建对话");
  expect(screen.queryByText(/private SQL/)).toBeNull();
  expect(screen.getByRole("button", { name: "新建对话" })).toBeEnabled();
});
