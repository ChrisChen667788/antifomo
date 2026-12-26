import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SavedList } from "./saved-list";

vi.mock("@/components/settings/app-preferences-provider", () => ({
  useAppPreferences: () => ({ t: (_key: string, fallback: string) => fallback }),
}));
afterEach(cleanup);

it("offers recovery on unavailable data without claiming an empty saved list", () => {
  render(<SavedList items={[]} dataSourceState="unavailable" />);
  expect(screen.getByRole("status")).toHaveAttribute("data-source-state", "unavailable");
  expect(screen.getByRole("link", { name: "重试" })).toHaveAttribute("href", "/saved");
  expect(screen.queryByText(/筛选条件下暂无/)).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
});
it("keeps an empty API response distinct from a retrieval failure", () => {
  render(<SavedList items={[]} dataSourceState="empty" />);
  expect(screen.getByRole("status")).toHaveAttribute("data-source-state", "empty");
  expect(screen.queryByRole("link", { name: "重试" })).toBeNull();
});
